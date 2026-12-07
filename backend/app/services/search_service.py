"""
Unified Search Service for Layer 3 Agents (A11-A15) and Section 4/10.A Verifier.

Provides:
- 30-day on-disk query cache (`runtime_data/search_cache/`) keyed by normalized query + date bucket
- Per-run result sharing & configurable Tavily call cap (`TAVILY_MAX_CALLS_PER_RUN`, default 25)
- Test / QA guard blocking live Tavily unless `ALLOW_LIVE_TAVILY=1`
- Circuit breaker on Tavily quota / auth / 5xx errors switching immediately to free fallbacks:
    - papers: OpenAlex, Crossref, arXiv, Semantic Scholar
    - books: Open Library, Google Books
    - moocs: cached verified catalogs + MIT OCW / NPTEL public pages
    - companies / speakers / competitions / universities: verified cache + direct official fetches
      (SIH, Kaggle, MIT OCW, NPTEL) + OpenAlex/Semantic Scholar author & institution discovery
"""
from __future__ import annotations

import hashlib
import html
import json
import logging
import os
import re
import sys
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import requests

from app.core.config import settings
from app.core.paths import SEARCH_CACHE_DIR, VERIFICATION_CACHE_DIR

logger = logging.getLogger(__name__)

SEARCH_CACHE_TTL_DAYS = 30
_BUCKET_SECONDS = SEARCH_CACHE_TTL_DAYS * 86400
_HTTP_TIMEOUT = (4.0, 8.0)
_USER_AGENT = "CourseCraft-Search/1.0 (academic curriculum research)"

_QUOTA_ERROR_MARKERS = (
    "usage limit",
    "exceeds your plan",
    "quota",
    "rate limit",
    "429",
    "402",
    "insufficient_quota",
    "credit",
)
_AUTH_ERROR_MARKERS = ("401", "403", "invalid api key", "unauthorized", "not configured")

_GLOBAL_LOCK = threading.Lock()
_GLOBAL_STATUS: Dict[str, Any] = {
    "status": "unknown",  # "ok" | "missing" | "exhausted" | "error" | "unknown"
    "quota_exhausted": False,
    "last_error": "",
    "updated_at": None,
}
_ACTIVE_SESSIONS: Dict[str, "SearchRunSession"] = {}
_THREAD_SESSION = threading.local()


@dataclass
class SearchResponse:
    results: List[Dict[str, Any]]
    provider: str  # "cache" | "shared" | "tavily" | "fallback:<names>" | "none"
    degraded: bool = False
    reason: str = ""
    from_cache: bool = False
    calls_used: int = 0
    calls_cap: int = 25


@dataclass
class SearchRunSession:
    run_id: str
    calls_cap: int = 25
    calls_used: int = 0
    cache_hits: int = 0
    shared_hits: int = 0
    fallback_calls: int = 0
    circuit_open: bool = False
    circuit_reason: str = ""
    quota_exhausted: bool = False
    shared_results: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)
    shared_by_category: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)
    query_log: List[Dict[str, Any]] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def summary(self) -> Dict[str, Any]:
        with self.lock:
            return {
                "run_id": self.run_id,
                "calls_used": self.calls_used,
                "calls_cap": self.calls_cap,
                "cache_hits": self.cache_hits,
                "shared_hits": self.shared_hits,
                "fallback_calls": self.fallback_calls,
                "circuit_open": self.circuit_open,
                "circuit_reason": self.circuit_reason,
                "quota_exhausted": self.quota_exhausted,
                "queries_logged": len(self.query_log),
            }


def get_search_run(run_id: str, cap: Optional[int] = None) -> SearchRunSession:
    resolved_cap = cap if cap is not None else int(getattr(settings, "TAVILY_MAX_CALLS_PER_RUN", 25) or 25)
    with _GLOBAL_LOCK:
        sess = _ACTIVE_SESSIONS.get(run_id)
        if sess is None:
            sess = SearchRunSession(run_id=run_id, calls_cap=resolved_cap)
            _ACTIVE_SESSIONS[run_id] = sess
        elif cap is not None:
            sess.calls_cap = cap
        return sess


def reset_search_run(run_id: str) -> None:
    with _GLOBAL_LOCK:
        _ACTIVE_SESSIONS.pop(run_id, None)


def get_current_search_session() -> Optional[SearchRunSession]:
    sess = getattr(_THREAD_SESSION, "session", None)
    return sess


def set_current_search_session(session: Optional[SearchRunSession]) -> Optional[SearchRunSession]:
    prev = getattr(_THREAD_SESSION, "session", None)
    _THREAD_SESSION.session = session
    return prev


@contextmanager
def search_run_scope(run_id: str, cap: Optional[int] = None):
    sess = get_search_run(run_id, cap=cap)
    prev = set_current_search_session(sess)
    try:
        yield sess
    finally:
        set_current_search_session(prev)
        s = sess.summary()
        logger.info(
            "[SEARCH_BUDGET] run=%s tavily_calls=%d/%d cache_hits=%d shared_hits=%d fallback=%d circuit_open=%s reason=%s",
            s["run_id"], s["calls_used"], s["calls_cap"], s["cache_hits"],
            s["shared_hits"], s["fallback_calls"], s["circuit_open"], s["circuit_reason"] or "none",
        )


def reset_global_quota_state() -> None:
    with _GLOBAL_LOCK:
        _GLOBAL_STATUS.update({
            "status": "unknown",
            "quota_exhausted": False,
            "last_error": "",
            "updated_at": None,
        })


def _get_tavily_api_key() -> str:
    key = (os.getenv("TAVILY_API_KEY") or getattr(settings, "TAVILY_API_KEY", "") or "").strip()
    if not key:
        try:
            from dotenv import load_dotenv
            load_dotenv()
            key = os.getenv("TAVILY_API_KEY", "").strip()
        except Exception:
            pass
    return key


def get_tavily_status() -> Dict[str, Any]:
    """Returns safe non-secret Tavily status for Settings UI (never exposes key value)."""
    key = _get_tavily_api_key()
    cap = int(os.getenv("TAVILY_MAX_CALLS_PER_RUN") or getattr(settings, "TAVILY_MAX_CALLS_PER_RUN", 25) or 25)
    with _GLOBAL_LOCK:
        snap = dict(_GLOBAL_STATUS)

    if not key:
        return {
            "configured": False,
            "status": "missing",
            "quota_exhausted": False,
            "calls_cap": cap,
            "message": "Tavily search key (TAVILY_API_KEY) is not set in backend .env. Research steps automatically use free academic and public catalogue sources.",
        }

    if snap.get("quota_exhausted") or snap.get("status") == "exhausted":
        return {
            "configured": True,
            "status": "exhausted",
            "quota_exhausted": True,
            "calls_cap": cap,
            "last_error": snap.get("last_error") or "Tavily plan usage limit exceeded",
            "message": "Tavily plan quota is exhausted. Research steps automatically fall back to free academic APIs (OpenAlex, Crossref, arXiv, Open Library, verified catalogues).",
        }

    if snap.get("status") == "error":
        return {
            "configured": True,
            "status": "error",
            "quota_exhausted": False,
            "calls_cap": cap,
            "last_error": snap.get("last_error") or "Tavily API error",
            "message": f"Tavily key is present in .env, but the last search failed ({snap.get('last_error') or 'unavailable'}). Free fallback sources are active.",
        }

    return {
        "configured": True,
        "status": "ok",
        "quota_exhausted": False,
        "calls_cap": cap,
        "message": f"Tavily search key loaded from backend .env (max {cap} calls per run with 30-day disk cache & free fallbacks).",
    }


def _is_live_tavily_blocked() -> bool:
    """Prevents accidental live Tavily quota burn inside automated tests or QA scripts."""
    allow_live = os.getenv("ALLOW_LIVE_TAVILY", "").strip().lower() in ("1", "true", "yes")
    if allow_live:
        return False
    in_test_or_qa = (
        os.getenv("TESTING") == "1"
        or os.getenv("COURSECRAFT_TESTING") == "1"
        or os.getenv("COURSECRAFT_QA") == "1"
        or ("pytest" in sys.modules)
    )
    return in_test_or_qa


def _normalize_query(query: str) -> str:
    return re.sub(r"\s+", " ", str(query or "").strip().lower())


def _current_date_bucket() -> int:
    return int(time.time() // _BUCKET_SECONDS)


def _cache_path(norm_query: str, date_bucket: int) -> Path:
    SEARCH_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(f"{norm_query}|{date_bucket}".encode("utf-8")).hexdigest()[:24]
    return SEARCH_CACHE_DIR / f"{digest}.json"


def _read_disk_cache(norm_query: str) -> Optional[List[Dict[str, Any]]]:
    bucket = _current_date_bucket()
    p = _cache_path(norm_query, bucket)
    if not p.exists():
        return None
    try:
        payload = json.loads(p.read_text(encoding="utf-8"))
        if payload.get("norm_query") != norm_query or payload.get("date_bucket") != bucket:
            return None
        expires_at = float(payload.get("expires_at") or 0)
        if expires_at and time.time() > expires_at:
            return None
        res = payload.get("results")
        if isinstance(res, list) and res:
            return res
    except Exception:
        return None
    return None


def _write_disk_cache(norm_query: str, results: List[Dict[str, Any]], provider: str) -> None:
    if not results:
        return
    bucket = _current_date_bucket()
    p = _cache_path(norm_query, bucket)
    try:
        p.write_text(
            json.dumps({
                "norm_query": norm_query,
                "date_bucket": bucket,
                "provider": provider,
                "cached_at": datetime.now(timezone.utc).isoformat(),
                "expires_at": time.time() + _BUCKET_SECONDS,
                "results": results,
            }, indent=2),
            encoding="utf-8",
        )
    except Exception as exc:
        logger.debug("Could not write search cache %s: %s", p, exc)


def _classify_error_reason(err_text: str, status_code: Optional[int] = None) -> tuple[bool, bool, str]:
    """Returns (is_trip_error, is_quota_or_missing, clean_reason)."""
    low = str(err_text or "").lower()
    if status_code in (401, 403) or any(m in low for m in _AUTH_ERROR_MARKERS):
        if "not configured" in low:
            return True, False, "Tavily key not configured in .env"
        return True, True, "Tavily API key unauthorized or invalid"
    if status_code in (402, 429) or any(m in low for m in _QUOTA_ERROR_MARKERS):
        return True, True, "Search service quota reached"
    if status_code is not None and status_code >= 500:
        return True, False, f"Search service upstream error (HTTP {status_code})"
    if "timeout" in low or "connection" in low:
        return False, False, "Search service network timeout"
    return True, False, "Search service unavailable"


def _call_tavily_raw(query: str, max_results: int = 5, *, search_depth: str = "basic") -> List[Dict[str, Any]]:
    """Single low-level Tavily call hook (easily stubbed/mocked in tests)."""
    api_key = _get_tavily_api_key()
    if not api_key:
        raise RuntimeError("TAVILY_API_KEY not configured")
    resp = requests.post(
        "https://api.tavily.com/search",
        json={
            "api_key": api_key,
            "query": query,
            "max_results": max_results,
            "search_depth": search_depth,
        },
        timeout=(5.0, 10.0),
    )
    if resp.status_code != 200:
        body_msg = ""
        try:
            j = resp.json()
            body_msg = str(j.get("detail") or j.get("error") or j.get("message") or resp.text[:200])
        except Exception:
            body_msg = resp.text[:200]
        raise RuntimeError(f"Tavily HTTP {resp.status_code}: {body_msg}")
    data = resp.json() or {}
    out: List[Dict[str, Any]] = []
    for item in data.get("results") or []:
        u = str(item.get("url") or "").strip()
        if u.startswith("http"):
            out.append({
                "title": str(item.get("title") or "").strip(),
                "url": u,
                "content": str(item.get("content") or "").strip(),
                "source": "Tavily",
            })
    return out


# ---------------------------------------------------------------------------
# Free Keyless Fallback Providers
# ---------------------------------------------------------------------------

def _http_get(url: str, *, fetch_fn: Optional[Callable[[str], Any]] = None) -> Optional[requests.Response]:
    if fetch_fn is not None:
        return fetch_fn(url)
    try:
        return requests.get(url, headers={"User-Agent": _USER_AGENT}, timeout=_HTTP_TIMEOUT, allow_redirects=True)
    except Exception:
        return None


def _reconstruct_openalex_abstract(inverted_index: Optional[Dict[str, List[int]]]) -> str:
    if not isinstance(inverted_index, dict) or not inverted_index:
        return ""
    pos_map: Dict[int, str] = {}
    for word, positions in inverted_index.items():
        if isinstance(positions, list):
            for pos in positions:
                pos_map[pos] = word
    return " ".join(pos_map[k] for k in sorted(pos_map.keys()))


def _fallback_papers(query: str, max_results: int = 6, *, fetch_fn: Optional[Callable[[str], Any]] = None) -> List[Dict[str, Any]]:
    """OpenAlex -> Crossref -> arXiv -> Semantic Scholar keyless search with strict 7-year & DOI/date rules."""
    from datetime import datetime
    from app.services.aap_section4_verifier import (
        _format_api_authors,
        format_paper_pub_date,
        get_recent_min_year,
        is_blocked_non_paper_title,
        is_blocked_non_paper_url,
        is_valid_paper_authors,
        is_valid_paper_journal,
        normalize_author_name,
    )

    out: List[Dict[str, Any]] = []
    seen_titles: set[str] = set()
    clean_q = re.sub(r"\b(?:recent research papers|site:\S+)\b", "", query, flags=re.IGNORECASE).strip() or query
    current_year = datetime.now().year
    min_year = get_recent_min_year(current_year)

    def _add(item: Dict[str, Any]) -> None:
        t = re.sub(r"\s+", " ", str(item.get("title") or "")).strip()
        u = str(item.get("url") or "").strip()
        if not t or not u.startswith("http"):
            return
        if is_blocked_non_paper_title(t) or is_blocked_non_paper_url(u):
            return
        pub_disp, pub_yr = format_paper_pub_date(item.get("published_date"), item.get("year"))
        if pub_yr < min_year or pub_disp == "--":
            return
        if not is_valid_paper_authors(item.get("authors")) or not is_valid_paper_journal(item.get("journal")):
            return
        item["published_date"] = pub_disp
        item["year"] = str(pub_yr)
        tk = re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()
        if tk and tk not in seen_titles:
            seen_titles.add(tk)
            out.append(item)

    # 1. OpenAlex
    resp_oa = _http_get(
        f"https://api.openalex.org/works?search={urllib.parse.quote_plus(clean_q)}&filter=from_publication_date:{min_year}-01-01,language:en,type:article,has_doi:true&per_page={max_results * 2}",
        fetch_fn=fetch_fn,
    )
    if resp_oa and getattr(resp_oa, "status_code", 0) == 200:
        try:
            for w in (resp_oa.json() or {}).get("results") or []:
                loc = w.get("primary_location") or {}
                src = loc.get("source") or {}
                abs_txt = _reconstruct_openalex_abstract(w.get("abstract_inverted_index"))
                auths = _format_api_authors(w.get("authorships") or [], is_crossref=False)
                jname = str(src.get("display_name") or "").strip()
                url = str(w.get("doi") or loc.get("landing_page_url") or "")
                _add({
                    "title": str(w.get("title") or ""),
                    "url": url,
                    "content": f"{auths} ({w.get('publication_year') or ''}) - {jname}. {abs_txt[:220]}".strip(),
                    "authors": auths,
                    "published_date": str(w.get("publication_date") or w.get("publication_year") or ""),
                    "year": str(w.get("publication_year") or ""),
                    "journal": jname,
                    "journal_url": str(src.get("homepage_url") or url),
                    "source": "OpenAlex",
                })
        except Exception:
            pass

    # 2. Crossref
    if len(out) < max_results:
        resp_cr = _http_get(
            f"https://api.crossref.org/works?query={urllib.parse.quote_plus(clean_q)}&filter=from-pub-date:{min_year}-01-01,type:journal-article,type:proceedings-article&rows={max_results * 2}",
            fetch_fn=fetch_fn,
        )
        if resp_cr and getattr(resp_cr, "status_code", 0) == 200:
            try:
                for w in ((resp_cr.json() or {}).get("message") or {}).get("items") or []:
                    title = ((w.get("title") or [""])[0] or "").strip()
                    auths = _format_api_authors(w.get("author") or [], is_crossref=True)
                    doi = str(w.get("DOI") or "")
                    url_c = f"https://doi.org/{doi}" if doi else str(w.get("URL") or "")
                    journal = ((w.get("container-title") or [""])[0] or "").strip()
                    issued = ((w.get("published-print") or w.get("published-online") or w.get("issued") or {}).get("date-parts") or [[""]])[0]
                    iso_d = "-".join(f"{int(x):02d}" for x in issued[:3] if x) if issued and issued[0] else ""
                    yr = str(issued[0]) if issued and issued[0] else ""
                    abs_txt = re.sub(r"<[^>]+>", " ", str(w.get("abstract") or "")).strip()
                    _add({
                        "title": title,
                        "url": str(url_c),
                        "content": f"{auths} - {journal}. {abs_txt[:220]}".strip(),
                        "authors": auths,
                        "published_date": iso_d or yr,
                        "year": yr,
                        "journal": journal,
                        "journal_url": str(w.get("URL") or url_c),
                        "source": "Crossref",
                    })
            except Exception:
                pass

    # 3. arXiv Atom API
    if len(out) < max_results:
        resp_ax = _http_get(
            f"https://export.arxiv.org/api/query?search_query=all:{urllib.parse.quote_plus(clean_q)}&max_results={max_results}",
            fetch_fn=fetch_fn,
        )
        if resp_ax and getattr(resp_ax, "status_code", 0) == 200:
            try:
                root = ET.fromstring(resp_ax.text)
                ns = {"atom": "http://www.w3.org/2005/Atom"}
                for entry in root.findall("atom:entry", ns):
                    title = re.sub(r"\s+", " ", (entry.findtext("atom:title", default="", namespaces=ns) or "")).strip()
                    url_ax = (entry.findtext("atom:id", default="", namespaces=ns) or "").strip()
                    url_ax = re.sub(r"v\d+$", "", url_ax.replace("http://", "https://"))
                    pub_ax = (entry.findtext("atom:published", default="", namespaces=ns) or "").strip()
                    summary = re.sub(r"\s+", " ", (entry.findtext("atom:summary", default="", namespaces=ns) or "")).strip()
                    raw_names = [
                        normalize_author_name(a.findtext("atom:name", default="", namespaces=ns) or "")
                        for a in entry.findall("atom:author", ns)
                    ]
                    raw_names = [n for n in raw_names if n]
                    auths = f"{', '.join(raw_names[:3])}, et al." if len(raw_names) > 3 else ", ".join(raw_names)
                    _add({
                        "title": title,
                        "url": url_ax,
                        "content": f"{auths} (arXiv preprint). {summary[:220]}".strip(),
                        "authors": auths,
                        "published_date": pub_ax[:10],
                        "journal": "arXiv preprint",
                        "journal_url": url_ax,
                        "is_arxiv": True,
                        "source": "arXiv",
                    })
            except Exception:
                pass

    # 4. Semantic Scholar Graph API (ONLY accept items with DOI or ArXiv ID, real venue, real date/authors)
    if len(out) < max_results:
        resp_s2 = _http_get(
            f"https://api.semanticscholar.org/graph/v1/paper/search?query={urllib.parse.quote_plus(clean_q)}&year={min_year}-{current_year}&limit={max_results}&fields=title,authors,year,venue,publicationDate,externalIds,abstract",
            fetch_fn=fetch_fn,
        )
        if resp_s2 and getattr(resp_s2, "status_code", 0) == 200:
            try:
                for p in (resp_s2.json() or {}).get("data") or []:
                    ext = p.get("externalIds") or {}
                    doi_s2 = str(ext.get("DOI") or "").strip()
                    arx_s2 = str(ext.get("ArXiv") or "").strip()
                    if not doi_s2 and not arx_s2:
                        continue
                    link_s2 = f"https://doi.org/{doi_s2}" if doi_s2 else f"https://arxiv.org/abs/{arx_s2}"
                    names = [
                        normalize_author_name(str(a.get("name") or ""))
                        for a in (p.get("authors") or [])
                        if isinstance(a, dict) and a.get("name")
                    ]
                    names = [n for n in names if n]
                    auths = f"{', '.join(names[:3])}, et al." if len(names) > 3 else ", ".join(names)
                    venue_s2 = str(p.get("venue") or "").strip()
                    is_arx_s2 = (not doi_s2 and bool(arx_s2)) or ("arxiv" in venue_s2.lower())
                    j_lbl = "arXiv preprint" if is_arx_s2 else venue_s2
                    _add({
                        "title": str(p.get("title") or ""),
                        "url": link_s2,
                        "content": f"{auths} ({p.get('year') or ''}) - {j_lbl}. {str(p.get('abstract') or '')[:220]}".strip(),
                        "authors": auths,
                        "published_date": str(p.get("publicationDate") or p.get("year") or ""),
                        "year": str(p.get("year") or ""),
                        "journal": j_lbl,
                        "journal_url": link_s2 if is_arx_s2 else "",
                        "is_arxiv": is_arx_s2,
                        "source": "Semantic Scholar",
                    })
            except Exception:
                pass

    return out[:max_results]


def _fallback_books(query: str, max_results: int = 6, *, fetch_fn: Optional[Callable[[str], Any]] = None) -> List[Dict[str, Any]]:
    """Open Library -> Google Books -> Crossref Books -> OpenAlex Books keyless fallback."""
    out: List[Dict[str, Any]] = []
    seen: set[str] = set()
    clean_q = re.sub(r"\b(?:textbook|ebook|e-book|site:\S+)\b", "", query, flags=re.IGNORECASE).replace('"', "").strip() or query

    def _add_book(entry: Dict[str, Any]) -> None:
        t = str(entry.get("title") or "").strip()
        u = str(entry.get("url") or "").strip()
        if not t or not u.startswith("http"):
            return
        tk = re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()
        if tk and tk not in seen:
            seen.add(tk)
            out.append(entry)

    ol_url = (
        f"https://openlibrary.org/search.json?q={urllib.parse.quote_plus(clean_q)}"
        f"&fields=key,title,author_name,publisher,first_publish_year,edition_count,has_fulltext,ia&limit={max_results}"
    )
    resp_ol = _http_get(ol_url, fetch_fn=fetch_fn)
    if (not resp_ol or getattr(resp_ol, "status_code", 0) != 200) and fetch_fn is None:
        resp_ol = _http_get(ol_url, fetch_fn=None)
    if resp_ol and getattr(resp_ol, "status_code", 0) == 200:
        try:
            for doc in (resp_ol.json() or {}).get("docs") or []:
                title = str(doc.get("title") or "").strip()
                key = str(doc.get("key") or "").strip()
                if not title or not key:
                    continue
                auths = ", ".join((doc.get("author_name") or [])[:3]) or "--"
                pubs = ", ".join((doc.get("publisher") or [])[:2]) or "Open Library"
                _add_book({
                    "title": title,
                    "url": f"https://openlibrary.org{key}",
                    "content": f"{auths} ({doc.get('first_publish_year') or '--'}) - {pubs}.",
                    "authors": auths,
                    "publisher": pubs,
                    "source": "Open Library",
                })
        except Exception:
            pass

    if len(out) < max_results:
        resp_gb = _http_get(
            f"https://www.googleapis.com/books/v1/volumes?q={urllib.parse.quote_plus(clean_q)}&maxResults={max_results}",
            fetch_fn=fetch_fn,
        )
        if resp_gb and getattr(resp_gb, "status_code", 0) == 200:
            try:
                for item in (resp_gb.json() or {}).get("items") or []:
                    vi = item.get("volumeInfo") or {}
                    title = str(vi.get("title") or "").strip()
                    u = str(vi.get("infoLink") or vi.get("previewLink") or "").strip()
                    if not title or not u.startswith("http"):
                        continue
                    auths = ", ".join((vi.get("authors") or [])[:3]) or "--"
                    _add_book({
                        "title": title,
                        "url": u,
                        "content": f"{auths} ({vi.get('publishedDate') or '--'}) - {vi.get('publisher') or 'Google Books'}.",
                        "authors": auths,
                        "publisher": str(vi.get("publisher") or "--"),
                        "source": "Google Books",
                    })
            except Exception:
                pass

    if len(out) < max_results:
        resp_cr = _http_get(
            f"https://api.crossref.org/works?query.bibliographic={urllib.parse.quote_plus(clean_q)}"
            f"&filter=type:book,type:monograph,type:edited-book,type:reference-book&rows={max_results}",
            fetch_fn=fetch_fn,
        )
        if resp_cr and getattr(resp_cr, "status_code", 0) == 200:
            try:
                for w in ((resp_cr.json() or {}).get("message") or {}).get("items") or []:
                    title = ((w.get("title") or [""])[0] or "").strip()
                    doi = str(w.get("DOI") or "").strip()
                    u = str(w.get("URL") or (f"https://doi.org/{doi}" if doi else "")).strip()
                    auths = ", ".join(f"{a.get('given', '')} {a.get('family', '')}".strip() for a in (w.get("author") or [])[:3]) or "--"
                    pub = str(w.get("publisher") or "--").strip()
                    _add_book({
                        "title": title,
                        "url": u,
                        "content": f"{auths} - {pub}.",
                        "authors": auths,
                        "publisher": pub,
                        "source": "Crossref",
                    })
            except Exception:
                pass

    if len(out) < max_results:
        resp_oa = _http_get(
            f"https://api.openalex.org/works?search={urllib.parse.quote_plus(clean_q)}&filter=type:book&per_page={max_results}",
            fetch_fn=fetch_fn,
        )
        if resp_oa and getattr(resp_oa, "status_code", 0) == 200:
            try:
                for w in (resp_oa.json() or {}).get("results") or []:
                    title = str(w.get("title") or "").strip()
                    loc = w.get("primary_location") or {}
                    u = str(loc.get("landing_page_url") or w.get("doi") or w.get("id") or "").strip()
                    auths = ", ".join(a.get("author", {}).get("display_name", "") for a in (w.get("authorships") or [])[:3] if a.get("author")) or "--"
                    src = ((loc.get("source") or {}).get("display_name") or "OpenAlex")
                    _add_book({
                        "title": title,
                        "url": u,
                        "content": f"{auths} ({w.get('publication_year') or '--'}) - {src}.",
                        "authors": auths,
                        "publisher": src,
                        "source": "OpenAlex",
                    })
            except Exception:
                pass

    return out[:max_results]


def _scan_verified_cache_for_subject(subject_tokens: set[str], keys: tuple[str, ...]) -> List[Dict[str, Any]]:
    """Finds verified items already stored in VERIFICATION_CACHE_DIR or SEARCH_CACHE_DIR matching subject."""
    found: List[Dict[str, Any]] = []
    seen_urls: set[str] = set()
    if VERIFICATION_CACHE_DIR.exists():
        for p in VERIFICATION_CACHE_DIR.glob("*.json"):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    continue
                for k in keys:
                    for item in data.get(k) or []:
                        if not isinstance(item, dict):
                            continue
                        url = str(item.get("url") or item.get("reference_url") or "").strip()
                        title = str(item.get("title") or item.get("name") or item.get("course_name") or item.get("company") or "").strip()
                        blob = f"{title} {item.get('course', '')} {item.get('relevance', '')}".lower()
                        toks = set(re.findall(r"[a-z]{4,}", blob))
                        if url.startswith("http") and url not in seen_urls and (not subject_tokens or len(subject_tokens & toks) >= 1):
                            seen_urls.add(url)
                            found.append({
                                "title": title or url,
                                "url": url,
                                "content": f"Verified cache ({item.get('conducted_by') or item.get('university') or item.get('organized_by') or k})",
                                "source": "verified_cache",
                            })
            except Exception:
                continue
    return found


def _subject_tokens(query: str) -> set[str]:
    stop = {"recent", "research", "papers", "industry", "applications", "use", "cases", "mooc", "course", "nptel", "coursera", "edx", "expert", "speaker", "conference", "talk", "student", "competition", "hackathon", "syllabus", "official"}
    return {t for t in re.findall(r"[a-z]{4,}", query.lower()) if t not in stop}


def _search_mit_ocw(clean_q: str, max_results: int = 5, *, fetch_fn: Optional[Callable[[str], Any]] = None) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    seen: set[str] = set()
    q_toks = _subject_tokens(clean_q)
    resp_mit = _http_get(f"https://ocw.mit.edu/search/?q={urllib.parse.quote_plus(clean_q)}", fetch_fn=fetch_fn)
    if resp_mit and getattr(resp_mit, "status_code", 0) == 200 and resp_mit.text:
        for m in re.finditer(r'href=["\'](/courses/[^"\']+)["\'][^>]*>(.*?)</a>', resp_mit.text, re.IGNORECASE | re.DOTALL):
            path_u = m.group(1).strip()
            txt = re.sub(r"<[^>]+>", " ", html.unescape(m.group(2))).strip()
            txt = re.sub(r"\s+", " ", txt)
            if not txt or len(txt) <= 5:
                continue
            full_u = f"https://ocw.mit.edu{path_u}"
            if full_u in seen:
                continue
            if q_toks and not (q_toks & _subject_tokens(f"{txt} {path_u}")):
                continue
            seen.add(full_u)
            out.append({
                "title": f"{txt[:90]} (MIT OCW)",
                "url": full_u,
                "content": f"Official MIT OpenCourseWare course: {txt[:180]}",
                "source": "MIT OCW",
            })
            if len(out) >= max_results:
                break
    return out


def _fallback_moocs(query: str, max_results: int = 6, *, fetch_fn: Optional[Callable[[str], Any]] = None) -> List[Dict[str, Any]]:
    toks = _subject_tokens(query)
    out = _scan_verified_cache_for_subject(toks, ("mooc_courses", "top_university_courses", "certifications", "refresher_training"))
    seen_u = {x["url"] for x in out}
    clean_q = re.sub(r"\b(?:MOOC|course|NPTEL|Coursera|edX|swayam|fdp|refresher|certification|site:\S+)\b", "", query, flags=re.IGNORECASE).replace('"', "").strip() or query

    # Direct MIT OCW search fetch
    if len(out) < max_results:
        for item in _search_mit_ocw(clean_q, max_results=max_results, fetch_fn=fetch_fn):
            if item["url"] not in seen_u:
                seen_u.add(item["url"])
                out.append(item)
                if len(out) >= max_results:
                    break

    # Coursera public search page links (/learn/... or /specializations/...) matching query tokens
    if len(out) < max_results:
        resp_c = _http_get(f"https://www.coursera.org/search?query={urllib.parse.quote_plus(clean_q)}", fetch_fn=fetch_fn)
        if resp_c and getattr(resp_c, "status_code", 0) == 200 and resp_c.text:
            for m in re.finditer(r'href=["\'](/(?:learn|specializations)/[a-z0-9\-]+)["\']', resp_c.text, re.IGNORECASE):
                slug_u = f"https://www.coursera.org{m.group(1).strip()}"
                if slug_u in seen_u:
                    continue
                slug_words = _subject_tokens(slug_u.replace("-", " "))
                if toks and not (toks & slug_words):
                    continue
                seen_u.add(slug_u)
                pretty = m.group(1).rsplit("/", 1)[-1].replace("-", " ").title()
                out.append({
                    "title": f"{pretty} (Coursera)",
                    "url": slug_u,
                    "content": f"Coursera course: {pretty}",
                    "source": "Coursera",
                })
                if len(out) >= max_results:
                    break

    return out[:max_results]


def _fallback_competitions(query: str, max_results: int = 6, *, fetch_fn: Optional[Callable[[str], Any]] = None) -> List[Dict[str, Any]]:
    toks = _subject_tokens(query)
    ql = query.lower()
    out = _scan_verified_cache_for_subject(toks, ("technical_competitions",))
    seen_urls = {x["url"] for x in out}
    official_sites = [
        ("Smart India Hackathon (SIH)", "https://sih.gov.in/", "Ministry of Education & AICTE national hackathon platform"),
        ("Kaggle Competitions", "https://www.kaggle.com/competitions", "Global applied computing and ML/AI data science competitions"),
        ("Unstop Engineering Hackathons", "https://unstop.com/hackathons", "University engineering and coding competitions across India"),
        ("Codabench AI Benchmarks", "https://www.codabench.org/", "Open machine learning and NLP shared benchmarks and challenges"),
    ]
    if any(k in ql for k in ("nlp", "language", "text", "linguistic", "semantic", "speech")):
        official_sites.insert(1, ("SemEval Shared Tasks (ACL SIGLEX)", "https://semeval.github.io/", "Annual international semantic evaluation and NLP shared tasks"))
    for name, u, desc in official_sites:
        if u in seen_urls:
            continue
        resp = _http_get(u, fetch_fn=fetch_fn)
        if resp and getattr(resp, "status_code", 0) in (200, 403):
            out.append({"title": name, "url": u, "content": desc, "source": "Direct Official"})
            seen_urls.add(u)
            if len(out) >= max_results:
                break
    return out[:max_results]


def _fallback_speakers_or_industry(query: str, category: str, max_results: int = 6, *, fetch_fn: Optional[Callable[[str], Any]] = None) -> List[Dict[str, Any]]:
    toks = _subject_tokens(query)
    if category == "universities":
        cache_keys = ("top_university_courses", "faculty_top_schools")
    elif category == "speakers":
        cache_keys = ("guest_speakers",)
    else:
        cache_keys = ("companies", "faculty_top_schools", "top_university_courses")
    out = _scan_verified_cache_for_subject(toks, cache_keys)
    seen = {x["url"] for x in out}

    clean_q = re.sub(r"\b(?:industry expert speaker|conference talk|applications use cases|official website|careers|syllabus|assignments|projects|homework|instructor|site:\S+)\b", "", query, flags=re.IGNORECASE).replace('"', "").strip() or query

    # University discovery without Tavily: query MIT OCW direct search + OpenAlex education-linked landing pages
    if category == "universities" and len(out) < max_results:
        for item in _search_mit_ocw(clean_q, max_results=max_results, fetch_fn=fetch_fn):
            if item["url"] not in seen:
                seen.add(item["url"])
                out.append(item)
                if len(out) >= max_results:
                    return out[:max_results]

    # Mine real active authors & affiliated institutions/labs from OpenAlex works for this subject
    resp = _http_get(
        f"https://api.openalex.org/works?search={urllib.parse.quote_plus(clean_q)}&sort=cited_by_count:desc&per_page={max_results}",
        fetch_fn=fetch_fn,
    )
    if resp and getattr(resp, "status_code", 0) == 200:
        try:
            for w in (resp.json() or {}).get("results") or []:
                paper_title = str(w.get("title") or "")[:90]
                for auth in (w.get("authorships") or [])[:2]:
                    author = auth.get("author") or {}
                    a_name = str(author.get("display_name") or "").strip()
                    a_url = str(author.get("orcid") or author.get("id") or "").strip()
                    insts = [str(ins.get("display_name") or "").strip() for ins in (auth.get("institutions") or []) if ins.get("display_name")]
                    org = ", ".join(insts[:2]) or "Research Institution"
                    if a_name and a_url.startswith("http") and a_url not in seen:
                        seen.add(a_url)
                        out.append({
                            "title": f"{a_name} ({org})" if category == "speakers" else f"{org} - {paper_title}",
                            "url": a_url,
                            "content": f"{a_name}, affiliated with {org}; cited research on {paper_title}",
                            "source": "OpenAlex Directory",
                        })
                        if len(out) >= max_results:
                            return out[:max_results]
        except Exception:
            pass
    return out[:max_results]


def _run_free_fallback(
    query: str,
    category: str,
    max_results: int = 5,
    *,
    fetch_fn: Optional[Callable[[str], Any]] = None,
) -> tuple[List[Dict[str, Any]], str]:
    cat = (category or "general").lower()
    if cat == "papers":
        res = _fallback_papers(query, max_results=max_results, fetch_fn=fetch_fn)
        return res, "fallback:openalex/crossref/arxiv/semanticscholar"
    if cat == "books":
        res = _fallback_books(query, max_results=max_results, fetch_fn=fetch_fn)
        return res, "fallback:openlibrary/googlebooks"
    if cat == "moocs":
        res = _fallback_moocs(query, max_results=max_results, fetch_fn=fetch_fn)
        return res, "fallback:cache/ocw"
    if cat == "competitions":
        res = _fallback_competitions(query, max_results=max_results, fetch_fn=fetch_fn)
        return res, "fallback:sih/kaggle/cache"
    if cat in ("speakers", "industry", "universities"):
        res = _fallback_speakers_or_industry(query, category=cat, max_results=max_results, fetch_fn=fetch_fn)
        return res, "fallback:cache/openalex"
    # General fallback checks verified cache -> OpenAlex
    res = _scan_verified_cache_for_subject(_subject_tokens(query), ("top_university_courses", "web_links", "mooc_courses"))
    if not res:
        res = _fallback_papers(query, max_results=max_results, fetch_fn=fetch_fn)
        return res, "fallback:openalex/crossref"
    return res[:max_results], "fallback:cache"


def search_web(
    query: str,
    *,
    max_results: int = 5,
    category: str = "general",
    search_depth: str = "basic",
    allow_network: bool = True,
    fetch_fn: Optional[Callable[[str], Any]] = None,
    tavily_caller: Optional[Callable[..., List[Dict[str, Any]]]] = None,
) -> SearchResponse:
    """Unified search entry point: shared session -> 30-day cache -> cap/circuit-breaker -> Tavily -> free fallbacks."""
    norm_q = _normalize_query(query)
    if not norm_q:
        return SearchResponse(results=[], provider="none", degraded=True, reason="Empty query")

    sess = get_current_search_session()
    default_cap = int(os.getenv("TAVILY_MAX_CALLS_PER_RUN") or getattr(settings, "TAVILY_MAX_CALLS_PER_RUN", 25) or 25)
    cap = sess.calls_cap if sess else default_cap

    # 1. Per-run shared exact-query hit
    if sess is not None:
        with sess.lock:
            if norm_q in sess.shared_results:
                sess.shared_hits += 1
                cached_r = list(sess.shared_results[norm_q])[:max_results]
                sess.query_log.append({"query": query, "category": category, "provider": "shared", "count": len(cached_r)})
                return SearchResponse(results=cached_r, provider="shared", from_cache=True, calls_used=sess.calls_used, calls_cap=cap)

    # 2. 30-day on-disk cache check
    disk_hits = _read_disk_cache(norm_q)
    if disk_hits is not None:
        if sess is not None:
            with sess.lock:
                sess.cache_hits += 1
                sess.shared_results[norm_q] = disk_hits
                sess.query_log.append({"query": query, "category": category, "provider": "cache", "count": len(disk_hits)})
        return SearchResponse(results=disk_hits[:max_results], provider="cache", from_cache=True, calls_used=sess.calls_used if sess else 0, calls_cap=cap)

    if not allow_network:
        return SearchResponse(results=[], provider="none", degraded=True, reason="Network disabled", calls_used=sess.calls_used if sess else 0, calls_cap=cap)

    # 3. Decide whether Tavily can be called (not tripped, under cap, not blocked by test/QA guard, key present)
    circuit_open = sess.circuit_open if sess else False
    circuit_reason = sess.circuit_reason if sess else ""
    calls_used = sess.calls_used if sess else 0
    caller = tavily_caller or _call_tavily_raw

    try_tavily = True
    skip_reason = ""
    if circuit_open:
        try_tavily = False
        skip_reason = circuit_reason or "Search service quota reached"
    elif calls_used >= cap:
        try_tavily = False
        skip_reason = f"Per-run Tavily cap reached ({calls_used}/{cap})"
    elif _is_live_tavily_blocked() and tavily_caller is None:
        try_tavily = False
        skip_reason = "Live Tavily disabled in test/QA mode (ALLOW_LIVE_TAVILY not set)"
    elif not _get_tavily_api_key() and tavily_caller is None:
        try_tavily = False
        skip_reason = "Tavily key not configured in .env"

    if try_tavily:
        try:
            if sess is not None:
                with sess.lock:
                    sess.calls_used += 1
            results = caller(query, max_results=max_results, search_depth=search_depth)
            with _GLOBAL_LOCK:
                _GLOBAL_STATUS.update({
                    "status": "ok",
                    "quota_exhausted": False,
                    "last_error": "",
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                })
            if results:
                _write_disk_cache(norm_q, results, "tavily")
            if sess is not None:
                with sess.lock:
                    sess.shared_results[norm_q] = results
                    sess.query_log.append({"query": query, "category": category, "provider": "tavily", "count": len(results)})
            return SearchResponse(
                results=results[:max_results],
                provider="tavily",
                calls_used=sess.calls_used if sess else 1,
                calls_cap=cap,
            )
        except Exception as exc:
            err_str = str(exc)
            m_code = re.search(r"HTTP\s+(\d{3})", err_str)
            s_code = int(m_code.group(1)) if m_code else None
            trip, is_quota, clean_reason = _classify_error_reason(err_str, status_code=s_code)
            skip_reason = clean_reason
            logger.warning("Tavily search failed (%s) -> switching to fallback [%s]: %s", category, clean_reason, err_str[:180])
            with _GLOBAL_LOCK:
                _GLOBAL_STATUS.update({
                    "status": "exhausted" if is_quota else "error",
                    "quota_exhausted": bool(is_quota),
                    "last_error": err_str[:200],
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                })
            if sess is not None and trip:
                with sess.lock:
                    sess.circuit_open = True
                    sess.circuit_reason = clean_reason
                    sess.quota_exhausted = bool(is_quota)

    # 4. Run Free Keyless Fallbacks
    if sess is not None:
        with sess.lock:
            sess.fallback_calls += 1
    fb_results, fb_provider = _run_free_fallback(query, category=category, max_results=max_results, fetch_fn=fetch_fn)

    base_reason = skip_reason or "Search service quota reached"
    if fb_results:
        _write_disk_cache(norm_q, fb_results, fb_provider)
        full_reason = f"{base_reason} - used fallback sources"
    else:
        full_reason = f"{base_reason} - no results"

    if sess is not None:
        with sess.lock:
            sess.shared_results[norm_q] = fb_results
            sess.query_log.append({
                "query": query,
                "category": category,
                "provider": fb_provider if fb_results else "none",
                "degraded": True,
                "reason": full_reason,
                "count": len(fb_results),
            })

    return SearchResponse(
        results=fb_results[:max_results],
        provider=fb_provider if fb_results else "none",
        degraded=True,
        reason=full_reason,
        calls_used=sess.calls_used if sess else 0,
        calls_cap=cap,
    )
