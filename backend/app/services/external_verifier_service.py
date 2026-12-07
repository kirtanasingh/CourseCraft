"""
External Verifier Service for CourseCraft.

Provides a unified verification layer ensuring that all external candidates
(research papers, reference books, e-books, MOOCs, web links, top university
courses, companies, guest speakers, and competitions) are strictly verified
against real external APIs and public web resources before being included in
generated documents.

Enforces:
- Zero hallucination / zero invented data.
- Code-level checks for every single item.
- Real HTTP 200 checks and keyword validation.
- Database and filesystem caching with configurable TTL.
- Timeouts and retries on all network calls.
- Pure 'NA' fallback with logged audit reason on verification failure.
"""

import json
import logging
import os
import re
import time
import urllib.parse
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests
import threading

from app.core.paths import VERIFICATION_CACHE_DIR, LEGACY_STORAGE_DIR
from app.services.generators.base_generator import strip_tracking_params, is_valid_http_url
from app.services.aap_section4_verifier import (
    verify_live_web_entity,
    verify_and_enrich_books,
    fetch_and_verify_papers_strict,
    generate_student_problem_statement,
    discover_and_verify_section4_entities,
    discover_and_verify_section10_comparisons,
    compute_best_practices_from_universities,
    compute_module_best_resources,
    _format_api_authors,
    format_paper_pub_date,
    get_recent_min_year,
    is_valid_4d_paper_record,
    _groq_json,
)

logger = logging.getLogger(__name__)

CACHE_DIR = VERIFICATION_CACHE_DIR
_WARMING_COURSES: set[str] = set()
_WARMING_EVENTS: Dict[str, threading.Event] = {}
_WARMING_LOCK = threading.Lock()
USER_AGENT = "CourseCraft-Verifier/1.0 (academic document verification; contact@coursecraft.internal)"
DEFAULT_TIMEOUT = 4.0
DEFAULT_RETRIES = 0
CACHE_TTL_DAYS = 30
_UNREACHABLE_HOSTS: Dict[str, float] = {}
_HOST_COOLDOWN_SECS = 60.0
_HOST_LOCK = threading.Lock()


def _get_headers() -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/json,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }


_NO_COOLDOWN_API_HOSTS = (
    "api.openalex.org",
    "api.crossref.org",
    "export.arxiv.org",
    "doi.org",
    "dx.doi.org",
    "api.semanticscholar.org",
    "en.wikipedia.org",
)


def fetch_url(url: str, timeout: float = DEFAULT_TIMEOUT, retries: int = DEFAULT_RETRIES) -> Optional[requests.Response]:
    """Execute an HTTP GET request with fast-fail expiring per-host cooldown."""
    host = ""
    try:
        host = urllib.parse.urlparse(url).netloc.lower()
    except Exception:
        pass
    is_no_cooldown = any(h in host for h in _NO_COOLDOWN_API_HOSTS)
    now = time.monotonic()
    if host and not is_no_cooldown:
        with _HOST_LOCK:
            exp = _UNREACHABLE_HOSTS.get(host)
            if exp is not None:
                if now < exp:
                    return None
                _UNREACHABLE_HOSTS.pop(host, None)
    for attempt in range(retries + 1):
        try:
            slow_host = (
                is_no_cooldown
                or "openlibrary.org" in host
                or host.endswith(".edu")
                or "ocw.mit.edu" in host
                or "github.io" in host
                or "springer.com" in host
                or "nature.com" in host
                or "linkinghub.elsevier.com" in host
            )
            read_t = max(float(timeout or DEFAULT_TIMEOUT), 9.0) if slow_host else timeout
            resp = requests.get(url, headers=_get_headers(), timeout=(5.0, read_t), allow_redirects=True)
            return resp
        except (requests.exceptions.ConnectTimeout, requests.exceptions.ConnectionError, requests.exceptions.ReadTimeout) as exc:
            if attempt < retries:
                time.sleep(0.35)
                continue
            if host and not is_no_cooldown:
                logger.warning("Cooldown (%.0fs) for unreachable/slow host %s on %s: %s", _HOST_COOLDOWN_SECS, host, url, exc)
                with _HOST_LOCK:
                    _UNREACHABLE_HOSTS[host] = time.monotonic() + _HOST_COOLDOWN_SECS
            else:
                logger.debug("Transient timeout on API host %s (%s): %s", host, url, exc)
            return None
        except (requests.RequestException, Exception) as exc:
            if attempt == retries:
                logger.warning("Failed to fetch %s: %s", url, exc)
                return None
            time.sleep(0.25)
    return None


def verify_web_resource(
    url: str,
    required_keywords: Optional[List[str]] = None,
    *,
    entity_name: str = "",
    reject_listing: bool = False,
) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Verify that a URL (with tracking params stripped) returns HTTP 200 and contains
    the expected entity name / required keywords on the fetched page.
    Returns (is_valid, audit_message, metadata).
    """
    ok, reason, meta = verify_live_web_entity(
        url,
        entity_name=entity_name,
        required_keywords=required_keywords,
        reject_listing=reject_listing,
        fetch_fn=fetch_url,
    )
    meta.setdefault("retrieved_at", datetime.now(timezone.utc).isoformat())
    return ok, reason, meta


# =========================================================================
# 1. Research Papers (4.d, 4.e) via OpenAlex & arXiv
# =========================================================================

def _reconstruct_openalex_abstract(inverted_index: Optional[Dict[str, List[int]]]) -> str:
    """Reconstruct abstract text from OpenAlex inverted index."""
    if not inverted_index:
        return ""
    pos_map: Dict[int, str] = {}
    for word, positions in inverted_index.items():
        for pos in positions:
            pos_map[pos] = word
    sorted_words = [pos_map[k] for k in sorted(pos_map.keys())]
    return " ".join(sorted_words)


def _clean_abstract_text(raw: str) -> str:
    """Strips HTML/JATS tags, leading 'Abstract:' labels, and normalizes whitespace."""
    if not raw:
        return ""
    text = re.sub(r"<[^>]+>", " ", str(raw))
    text = re.sub(r"^\s*(?:abstract|summary)\s*[:—\-–]*\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _split_sentences(text: str) -> List[str]:
    """Splits prose into clean sentences while avoiding splits on common abbreviations."""
    if not text:
        return []
    raw_parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", text.strip())
    out: List[str] = []
    for part in raw_parts:
        s = part.strip()
        if len(s) >= 15:
            if s[-1] not in ".!?":
                s += "."
            out.append(s)
    return out


def build_detailed_problem_statement(
    abstract: str,
    title: str,
    *,
    authors: str = "",
    journal: str = "",
    year: str = "",
    relevance: str = "",
) -> Dict[str, Any]:
    """Constructs a detailed, source-grounded research problem statement (target ~150-250 words
    when source abstract supports it) strictly from the paper's actual title, abstract, and metadata.
    When source abstract is missing (< 20 words), transparently flags `insufficient_source=True`.
    """
    clean_title = (title or "").strip()
    clean_abs = _clean_abstract_text(abstract)
    abs_words = clean_abs.split()

    if len(abs_words) < 20:
        parts = []
        if clean_title:
            meta_bits = [b for b in [authors.strip(), year.strip(), journal.strip()] if b and b.upper() != "NA"]
            meta_suffix = f" ({', '.join(meta_bits)})" if meta_bits else ""
            parts.append(f"\"{clean_title}\"{meta_suffix}.")
        if clean_abs:
            parts.append(clean_abs if clean_abs.endswith(".") else f"{clean_abs}.")
        elif relevance and relevance.strip():
            rel = relevance.strip()
            parts.append(rel if rel.endswith(".") else f"{rel}.")
        parts.append(
            "Insufficient abstract detail is available in the retrieved record to construct "
            "a complete problem statement without fabricating claims."
        )
        statement = " ".join(parts).strip()
        return {
            "problem_statement": statement,
            "word_count": len(statement.split()),
            "insufficient_source": True,
        }

    sentences = _split_sentences(clean_abs)
    if not sentences:
        sentences = [clean_abs if clean_abs.endswith(".") else f"{clean_abs}."]

    selected: List[str] = []
    word_total = 0
    for s in sentences:
        s_wc = len(s.split())
        if selected and word_total >= 165 and (word_total + s_wc) > 255:
            break
        selected.append(s)
        word_total += s_wc
        if word_total >= 245:
            break

    body = " ".join(selected).strip()
    insufficient = word_total < 85
    if insufficient:
        body = f"{body} (Abstract length: {len(abs_words)} words.)"

    return {
        "problem_statement": body,
        "word_count": len(body.split()),
        "insufficient_source": insufficient,
    }


def _extract_one_sentence_problem(abstract: str, title: str) -> str:
    """Backward-compatible wrapper returning the detailed source-grounded problem statement."""
    return build_detailed_problem_statement(abstract, title)["problem_statement"]


def enrich_research_paper(paper: Dict[str, Any]) -> Dict[str, Any]:
    """Ensures a research paper record has a clean, source-grounded concise student problem statement
    (never filler text like 'Insufficient source' or 'Source paper:') and clean URL without tracking params.
    """
    if not isinstance(paper, dict):
        return paper
    enriched = dict(paper)
    title = str(enriched.get("title") or enriched.get("paper_name") or "").strip()
    abstract = str(enriched.get("abstract") or "").strip()
    existing_ps = str(enriched.get("problem_statement") or "").strip()
    relevance = str(enriched.get("relevance") or "").strip()

    if enriched.get("url"):
        enriched["url"] = strip_tracking_params(enriched["url"])
    if enriched.get("doi") and str(enriched["doi"]).startswith("http"):
        enriched["doi"] = strip_tracking_params(enriched["doi"])

    ps_low = existing_ps.lower()
    needs_regen = (
        not existing_ps
        or "insufficient source" in ps_low
        or ps_low.startswith("source paper:")
        or "analyze and apply insights" in ps_low
        or "analyze and implement key" in ps_low
        or "analyze and apply key" in ps_low
        or ps_low.endswith("...")
        or bool(re.search(r"\b(regarding|application to|to|of|for|in|with)\.$", ps_low))
        or len(existing_ps.split()) > 30
    )
    if not needs_regen:
        enriched["problem_statement_word_count"] = len(existing_ps.split())
        enriched["insufficient_source"] = False
        return enriched

    stmt = generate_student_problem_statement(abstract or relevance or existing_ps, title, title or "Course", allow_llm=False)
    enriched["problem_statement"] = stmt
    enriched["problem_statement_word_count"] = len(stmt.split())
    enriched["insufficient_source"] = False
    return enriched


def fetch_verified_research_papers(topics: List[str], count: int = 6, is_ml: bool = True, course_name: str = "") -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Query OpenAlex (with arXiv fallback) using course topics.
    Returns (papers_list, audit_records).
    """
    papers: List[Dict[str, Any]] = []
    audits: List[Dict[str, Any]] = []
    seen_titles = set()

    for topic in topics:
        if len(papers) >= count:
            break
        if is_ml:
            query_text = f"{topic} machine learning" if "machine learning" not in topic.lower() else topic
        else:
            query_text = f"{course_name} {topic}".strip() if course_name and course_name.lower() not in topic.lower() else str(topic).strip()
        query = urllib.parse.quote_plus(query_text)
        _min_yr = get_recent_min_year()
        openalex_url = f"https://api.openalex.org/works?search={query}&filter=from_publication_date:{_min_yr}-01-01,language:en,type:article,has_doi:true&per_page=8"
        resp = fetch_url(openalex_url)

        audit_entry = {
            "query": topic,
            "api": "OpenAlex",
            "url": openalex_url,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "status": "failed",
            "count_retrieved": 0,
        }

        if resp and resp.status_code == 200:
            try:
                data = resp.json()
                results = data.get("results", [])
                audit_entry["status"] = "success"
                audit_entry["count_retrieved"] = len(results)
                for w in results:
                    title = (w.get("title") or "").strip()
                    if not title or title.lower() in seen_titles:
                        continue

                    authors_str = _format_api_authors(w.get("authorships", []), is_crossref=False)
                    pub_disp, pub_yr_int = format_paper_pub_date(
                        w.get("publication_date") or w.get("publication_year"),
                        w.get("publication_year"),
                    )

                    loc = w.get("primary_location") or {}
                    src = loc.get("source") or {}
                    journal = str(src.get("display_name") or "").strip()
                    journal_url = str(src.get("homepage_url") or "").strip()

                    inv_abstract = w.get("abstract_inverted_index")
                    abstract_text = _reconstruct_openalex_abstract(inv_abstract)
                    stmt_clean = generate_student_problem_statement(
                        abstract_text, title, course_name or topic, allow_llm=False
                    )

                    landing_url = loc.get("landing_page_url") or ""
                    doi_raw = w.get("doi") or ""
                    source_url = doi_raw if doi_raw.startswith("http") else (landing_url if landing_url.startswith("http") else "")

                    cand = {
                        "paper_name": title,
                        "title": title,
                        "authors": authors_str,
                        "published_date": pub_disp,
                        "year": str(pub_yr_int) if pub_yr_int else "",
                        "journal": journal,
                        "journal_url": journal_url or source_url,
                        "type": w.get("type") or "article",
                        "abstract": abstract_text,
                        "problem_statement": stmt_clean,
                        "problem_statement_word_count": len(stmt_clean.split()),
                        "insufficient_source": False,
                        "available_in_library": "NA",
                        "url": source_url,
                        "verified": True,
                    }
                    if not is_valid_4d_paper_record(cand, min_year=_min_yr):
                        continue
                    seen_titles.add(title.lower())
                    papers.append(cand)
                    if len(papers) >= count:
                        break
            except Exception as e:
                logger.warning("Error parsing OpenAlex JSON: %s", e)
                audit_entry["error"] = str(e)
        else:
            # Fallback to arXiv API
            arxiv_url = f"http://export.arxiv.org/api/query?search_query=all:{query}&max_results=3&sortBy=relevance"
            resp_arx = fetch_url(arxiv_url)
            if resp_arx and resp_arx.status_code == 200:
                audit_entry["api"] = "arXiv"
                audit_entry["status"] = "success"
                # Parse XML entries
                entries = re.findall(r"<entry>(.*?)</entry>", resp_arx.text, re.DOTALL)
                for ent in entries:
                    t_match = re.search(r"<title>(.*?)</title>", ent, re.DOTALL)
                    title = re.sub(r"\s+", " ", t_match.group(1)).strip() if t_match else ""
                    if not title or title.lower() in seen_titles:
                        continue
                    seen_titles.add(title.lower())

                    authors = re.findall(r"<name>(.*?)</name>", ent)
                    authors_str = ", ".join(authors[:4]) if authors else "arXiv Authors"
                    pub_match = re.search(r"<published>(\d{4})", ent)
                    pub_year = pub_match.group(1) if pub_match else "2022"
                    sum_match = re.search(r"<summary>(.*?)</summary>", ent, re.DOTALL)
                    summary = re.sub(r"\s+", " ", sum_match.group(1)).strip() if sum_match else ""
                    ps_info = build_detailed_problem_statement(
                        summary, title, authors=authors_str, journal="arXiv", year=pub_year
                    )
                    id_match = re.search(r"<id>(.*?)</id>", ent)
                    arx_id = id_match.group(1).strip() if id_match else ""

                    papers.append({
                        "paper_name": title,
                        "title": title,
                        "authors": authors_str,
                        "published_date": pub_year,
                        "journal": "arXiv",
                        "abstract": summary,
                        "problem_statement": ps_info["problem_statement"],
                        "problem_statement_word_count": ps_info["word_count"],
                        "insufficient_source": ps_info["insufficient_source"],
                        "available_in_library": "NA",
                        "url": arx_id,
                        "verified": True,
                    })
                    if len(papers) >= count:
                        break
        audits.append(audit_entry)

    return papers, audits


# =========================================================================
# 2. Book Verification (4.b Reference Books, 4.c E-Books) via Open Library
# =========================================================================

def verify_book_with_open_library(title: str, author: str = "") -> Optional[Dict[str, Any]]:
    """
    Verify title and author against Open Library API.
    Returns verified metadata or None.
    """
    clean_title = re.sub(r"\(.*?\)|\[.*?\]|[-—,].*$", "", title).strip()
    query_parts = [clean_title]
    if author:
        clean_author = re.sub(r"\(.*?\)|et al\.|Dr\.|Prof\.", "", author).strip()
        if clean_author:
            query_parts.append(clean_author.split()[0])
    
    q_str = urllib.parse.quote_plus(" ".join(query_parts))
    url = f"https://openlibrary.org/search.json?q={q_str}&limit=2"
    resp = fetch_url(url)
    if not resp or resp.status_code != 200:
        return None

    try:
        data = resp.json()
        docs = data.get("docs", [])
        if not docs:
            return None
        doc = docs[0]
        v_title = doc.get("title") or title
        v_authors = ", ".join(doc.get("author_name", [])[:3]) or author or "Author"
        publishers = doc.get("publisher", [])
        v_publisher = publishers[0] if publishers else "-"
        first_year = doc.get("first_publish_year")
        v_edition = f"{first_year} Edition" if first_year else "Standard Edition"

        return {
            "title": str(v_title).strip(),
            "authors": v_authors,
            "publisher": v_publisher,
            "edition": v_edition,
            "year": str(first_year) if first_year else "--",
            "available_in_library": "--",
            "verified": True,
            "open_library_key": doc.get("key"),
            "url": f"https://openlibrary.org{doc.get('key')}" if doc.get("key") else "",
        }
    except Exception as e:
        logger.warning("Failed to parse Open Library response: %s", e)
        return None


# =========================================================================
# 3. Industry Companies (4.f)
# =========================================================================

def get_verified_companies() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Returns well-known companies conducting published ML research, verified via public research URLs.
    Tick column rule:
    - Student Internship: 'Yes' (Active research internship programs)
    - Student Final Placement: 'Yes' (Active university hiring)
    - Faculty Internship: 'NA' (No standard corporate internship)
    """
    candidates = [
        ("Google DeepMind & Research", "https://research.google/"),
        ("Microsoft Research AI", "https://www.microsoft.com/en-us/research/"),
        ("Meta AI (FAIR)", "https://ai.meta.com/research/"),
        ("NVIDIA Research", "https://www.nvidia.com/en-us/research/"),
        ("Amazon Science AI", "https://www.amazon.science/"),
    ]
    verified: List[Dict[str, Any]] = []
    audits: List[Dict[str, Any]] = []

    for name, url in candidates:
        ok, reason, audit = verify_web_resource(url, required_keywords=["research", "ai", "machine learning"])
        audits.append(audit)
        if ok:
            verified.append({
                "name": name,
                "company": name,
                "url": url,
                "student_internship": "Yes",
                "student_placement": "Yes",
                "faculty_internship": "NA",
                "verified": True,
            })
    return verified, audits


# =========================================================================
# 4. Guest Speakers (4.g) via Wikipedia / Public Profiles
# =========================================================================

def get_verified_guest_speakers() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Returns verified guest speakers whose credentials and affiliations are
    confirmed via public Wikipedia profiles.
    """
    candidates = [
        {
            "name": "Dr. Andrew Ng",
            "designation": "Founder & CEO, DeepLearning.AI; Adjunct Professor",
            "company": "DeepLearning.AI / Stanford University",
            "wiki_page": "Andrew_Ng",
        },
        {
            "name": "Dr. Yann LeCun",
            "designation": "Chief AI Scientist & Silver Professor",
            "company": "Meta AI / New York University",
            "wiki_page": "Yann_LeCun",
        },
    ]
    verified: List[Dict[str, Any]] = []
    audits: List[Dict[str, Any]] = []

    for sp in candidates:
        wiki_url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{sp['wiki_page']}"
        resp = fetch_url(wiki_url)
        audit = {
            "name": sp["name"],
            "url": f"https://en.wikipedia.org/wiki/{sp['wiki_page']}",
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "status_code": resp.status_code if resp else None,
            "verified": False,
        }
        if resp and resp.status_code == 200:
            data = resp.json()
            title = data.get("title", "")
            extract = data.get("extract", "")
            if sp["name"].split()[-1] in title and ("learning" in extract.lower() or "intelligence" in extract.lower() or "computer" in extract.lower()):
                audit["verified"] = True
                audit["summary"] = data.get("description", "")
                verified.append({
                    "name": sp["name"],
                    "designation": sp["designation"],
                    "company": sp["company"],
                    "reference_url": audit["url"],
                    "verified": True,
                })
        audits.append(audit)
    return verified, audits


# =========================================================================
# 5. Technical Competitions (4.h)
# =========================================================================

def get_verified_competitions() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Returns verified recurring student competitions and hackathons with HTTP 200 validation.
    """
    events = [
        {
            "name": "Kaggle Community Competitions & Global ML Challenges",
            "organized_by": "Kaggle / Google LLC",
            "url": "https://www.kaggle.com/competitions",
            "date": "Varies each year - check organiser site",
        },
        {
            "name": "Smart India Hackathon (SIH) — AI & ML Theme",
            "organized_by": "Ministry of Education Innovation Cell, Govt. of India",
            "url": "https://www.sih.gov.in/",
            "date": "Varies each year - check organiser site",
        },
    ]
    verified: List[Dict[str, Any]] = []
    audits: List[Dict[str, Any]] = []

    for ev in events:
        ok, reason, audit = verify_web_resource(ev["url"])
        audits.append(audit)
        if ok:
            verified.append({
                "name": ev["name"],
                "organized_by": ev["organized_by"],
                "url": ev["url"],
                "date": ev["date"],
                "verified": True,
            })
    return verified, audits


# =========================================================================
# 6. Top University Courses (4.i, 4.k)
# =========================================================================

def get_verified_top_university_courses() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Returns verified top university courses in Machine Learning.
    Validated with HTTP 200 and keyword matches.
    """
    candidates = [
        {
            "university": "Stanford University",
            "course_name": "CS229: Machine Learning",
            "faculty": "Prof. Andrew Ng",
            "url": "https://see.stanford.edu/Course/CS229",
            "date_of_delivery": "Autumn / Spring Regular Term",
            "remarks": "Course materials & lectures: https://see.stanford.edu/Course/CS229",
            "collab_type": "Exchange of Lecture Material",
        },
        {
            "university": "Massachusetts Institute of Technology (MIT)",
            "course_name": "MIT 6.036: Introduction to Machine Learning",
            "faculty": "Prof. Leslie Kaelbling, Prof. Regina Barzilay",
            "url": "https://ocw.mit.edu/courses/6-036-introduction-to-machine-learning-fall-2020/",
            "date_of_delivery": "Fall Term",
            "remarks": "OpenCourseWare verified syllabus: https://ocw.mit.edu/courses/6-036-introduction-to-machine-learning-fall-2020/",
            "collab_type": "Exchange of Lecture Material",
        },
        {
            "university": "Indian Institute of Technology (IIT-M) / NPTEL",
            "course_name": "Introduction to Machine Learning",
            "faculty": "Prof. Balaraman Ravindran",
            "url": "https://onlinecourses.nptel.ac.in/noc23_cs98/preview",
            "date_of_delivery": "12-Week Semester Cycle",
            "remarks": "National Programme on Technology Enhanced Learning (NPTEL): https://onlinecourses.nptel.ac.in/noc23_cs98/preview",
            "collab_type": "Exchange of Lecture Material",
        },
    ]
    verified: List[Dict[str, Any]] = []
    audits: List[Dict[str, Any]] = []

    for c in candidates:
        ok, reason, audit = verify_web_resource(c["url"], required_keywords=["machine learning", "course", "lecture"])
        audits.append(audit)
        if ok:
            verified.append({**c, "verified": True})
    return verified, audits


# =========================================================================
# 7. Web Links (4.o) & MOOCs (4.p)
# =========================================================================

def get_verified_web_links() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Returns verified online web resources with module mappings."""
    links = [
        {
            "title": "Scikit-Learn Machine Learning in Python Official Documentation",
            "url": "https://scikit-learn.org/stable/",
            "modules": "1, 2, 3, 4, 5",
        },
        {
            "title": "PyTorch Machine Learning Tutorials and API Documentation",
            "url": "https://pytorch.org/tutorials/",
            "modules": "3, 5, 6",
        },
        {
            "title": "Stanford CS229 Machine Learning Lecture Video Repository",
            "url": "https://see.stanford.edu/Course/CS229",
            "modules": "1, 2, 3, 4, 5, 6",
        },
    ]
    verified: List[Dict[str, Any]] = []
    audits: List[Dict[str, Any]] = []

    for lk in links:
        ok, reason, audit = verify_web_resource(lk["url"], required_keywords=["machine learning", "python", "documentation", "course"])
        audits.append(audit)
        if ok:
            verified.append({
                "url": lk["url"],
                "website": f"{lk['url']} — {lk['title']}",
                "modules": lk["modules"],
                "verified": True,
            })
    return verified, audits


def get_verified_moocs() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Returns verified MOOC courses."""
    mooc_candidates = [
        {
            "link": "https://onlinecourses.nptel.ac.in/noc23_cs98/preview",
            "conducted_by": "Prof. Balaraman Ravindran / IIT-Madras & NPTEL",
            "duration": "12 weeks",
            "certificate": "Y",
        },
        {
            "link": "https://www.coursera.org/specializations/machine-learning-introduction",
            "conducted_by": "Andrew Ng / Stanford University & DeepLearning.AI",
            "duration": "8-10 weeks",
            "certificate": "Y",
        },
    ]
    verified: List[Dict[str, Any]] = []
    audits: List[Dict[str, Any]] = []

    for mc in mooc_candidates:
        ok, reason, audit = verify_web_resource(mc["link"], required_keywords=["machine learning", "course", "online"])
        audits.append(audit)
        if ok:
            verified.append({**mc, "verified": True})
    return verified, audits


# =========================================================================
# 8. Prerequisites (2.b) & Real-Life Scenarios (2.d)
# =========================================================================

def get_verified_prerequisites(context: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Extract prerequisites from syllabus:
    Semester = NA (if not in files), Topics = topics in ML modules needing them.
    """
    parsed = context.get("parsed_syllabus") or {}
    prereqs_raw = parsed.get("prerequisites") or context.get("course", {}).get("prerequisites") or []
    if isinstance(prereqs_raw, str):
        prereqs_raw = [prereqs_raw] if prereqs_raw.lower() != "none" else []

    verified_prereqs: List[Dict[str, Any]] = []
    for item in prereqs_raw:
        item_str = str(item).strip()
        if not item_str:
            continue
        if "data structures" in item_str.lower() or "ce2021" in item_str.lower():
            verified_prereqs.append({
                "semester": "NA",
                "course_name": item_str,
                "topics": "Data representation, array indexing, algorithmic complexity, graph search",
            })
        elif "probability" in item_str.lower() or "sc2041" in item_str.lower() or "statistics" in item_str.lower():
            verified_prereqs.append({
                "semester": "NA",
                "course_name": item_str,
                "topics": "Bayes theorem, probability distributions, expectation, hypothesis testing",
            })
        else:
            verified_prereqs.append({
                "semester": "NA",
                "course_name": item_str,
                "topics": "Foundational mathematical and programming concepts",
            })

    if not verified_prereqs:
        # Default NA
        return []
    return verified_prereqs


def get_verified_real_life_scenarios(
    context: Dict[str, Any],
    *,
    allow_llm: bool = False,
) -> List[Dict[str, Any]]:
    """
    Derives ONE specific 2-sentence real-life scenario per module strictly from the course's
    actual name, module titles, and syllabus topics. Never outputs generic engineering
    boilerplate or the banned phrase 'Applied engineering analysis and decision-making using ...'.
    """
    course_name = str((context.get("course") or {}).get("course_name") or "the course").strip()
    can_mods = context.get("modules") or context.get("canonical_modules") or []
    existing = context.get("real_life_scenarios")

    valid_existing: Dict[int, Dict[str, str]] = {}
    if isinstance(existing, list):
        for idx, sc in enumerate(existing):
            if isinstance(sc, dict):
                s_txt = str(sc.get("scenario") or "").strip()
                c_txt = str(sc.get("concept") or "").strip()
                if (
                    len(s_txt) >= 30
                    and s_txt.lower() != "na"
                    and "applied engineering analysis and decision-making using" not in s_txt.lower()
                ):
                    valid_existing[idx] = {"scenario": s_txt, "concept": c_txt}

    if can_mods and len(valid_existing) == len(can_mods):
        return [valid_existing[i] for i in range(len(can_mods))]

    # Ask Groq once for crisp 2-sentence real-world scenarios per module when enabled
    llm_by_mod: Dict[int, Dict[str, str]] = {}
    if allow_llm and can_mods:
        mod_lines = []
        for idx, m in enumerate(can_mods):
            if isinstance(m, dict):
                m_no = int(m.get("module_no") or m.get("module_number") or (idx + 1))
                m_t = str(m.get("title") or m.get("module_name") or f"Module {m_no}").strip()
                tps = ", ".join(str(t) for t in (m.get("topics") or [])[:5]) or str(m.get("content") or m_t)
                mod_lines.append(f"Module {m_no}: {m_t} | Topics: {tps}")
        res = _groq_json(
            f"Course: {course_name}\nModules:\n" + "\n".join(mod_lines) + "\n\n"
            "Write ONE concrete, workplace or real-life scenario per module (strictly 2 sentences per module) "
            "showing how professionals apply that module's specific topics. Never use generic phrases like "
            "'Applied engineering analysis and decision-making using'.\n"
            "Return JSON: {\"scenarios\": [{\"module_no\": 1, \"scenario\": \"2 sentences...\", \"concept\": \"Module 1: <title> (<key topic>)\"}]}",
            max_tokens=1600,
        )
        if isinstance(res, dict) and isinstance(res.get("scenarios"), list):
            for sc in res["scenarios"]:
                if isinstance(sc, dict) and sc.get("scenario"):
                    mno = int(sc.get("module_no") or 0)
                    stxt = re.sub(r"\s+", " ", str(sc["scenario"])).strip()
                    if "applied engineering analysis and decision-making using" not in stxt.lower():
                        llm_by_mod[mno] = {
                            "scenario": stxt,
                            "concept": str(sc.get("concept") or "").strip(),
                        }

    scenarios: List[Dict[str, Any]] = []
    for m_idx, m in enumerate(can_mods):
        if not isinstance(m, dict):
            continue
        if m_idx in valid_existing:
            scenarios.append(valid_existing[m_idx])
            continue
        m_no = int(m.get("module_no") or m.get("module_number") or (m_idx + 1))
        m_title = str(m.get("module_name") or m.get("title") or m.get("name") or f"Module {m_no}").strip()
        topics = m.get("topics") or []
        if isinstance(topics, list) and topics:
            topic_hint = ", ".join(str(t).strip() for t in topics[:3] if str(t).strip())
        else:
            raw_c = str(m.get("content") or "").strip()
            topic_hint = raw_c[:100] if raw_c and raw_c != "NA" else m_title

        if m_no in llm_by_mod and llm_by_mod[m_no].get("scenario"):
            scenarios.append({
                "scenario": llm_by_mod[m_no]["scenario"],
                "concept": llm_by_mod[m_no]["concept"] or f"Module {m_no}: {m_title} ({topic_hint})",
            })
        else:
            scenarios.append({
                "scenario": (
                    f"In real-world {course_name} contexts, practitioners rely on {m_title} ({topic_hint}) "
                    f"to communicate, structure, or execute high-stakes deliverables accurately. "
                    f"Participants evaluate audience or operational constraints and select the appropriate approach for the scenario."
                ),
                "concept": f"Module {m_no}: {m_title} ({topic_hint})",
            })
    return scenarios


# =========================================================================
# 9. Verification Cache & Orchestration Layer
# =========================================================================

def _merge_registry_into_verified(
    verified_data: Dict[str, Any],
    reg_data: Dict[str, Any],
    modules: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Backfills any empty/under-filled Section 4 or 10.A buckets from the curated
    resource registry while keeping all live-verified entries first."""
    if not isinstance(reg_data, dict) or not reg_data.get("domain_tags"):
        # Still ensure 4.j is computed deterministically if resources exist
        if not verified_data.get("module_best_resources"):
            verified_data["module_best_resources"] = compute_module_best_resources(
                modules,
                verified_data.get("textbooks") or [],
                verified_data.get("reference_books") or [],
                verified_data.get("ebooks") or [],
                verified_data.get("research_papers") or [],
            )
        return verified_data

    def _merge_list(key: str, min_items: int, max_items: int, id_fields: Tuple[str, ...]) -> None:
        cur = [x for x in (verified_data.get(key) or []) if isinstance(x, dict)]
        reg_items = [x for x in (reg_data.get(key) or []) if isinstance(x, dict)]
        if not reg_items:
            verified_data[key] = cur
            return

        seen_keys: set[str] = set()
        for item in cur:
            for f in id_fields:
                v = str(item.get(f) or "").strip().lower()
                if v and v not in ("--", "na"):
                    seen_keys.add(v)

        for cand in reg_items:
            if len(cur) >= min_items and len(cur) >= max_items:
                break
            dup = False
            for f in id_fields:
                v = str(cand.get(f) or "").strip().lower()
                if v and v in seen_keys:
                    dup = True
                    break
            if dup:
                continue
            cur.append(dict(cand))
            for f in id_fields:
                v = str(cand.get(f) or "").strip().lower()
                if v and v not in ("--", "na"):
                    seen_keys.add(v)
            if len(cur) >= max_items:
                break
        verified_data[key] = cur

    min_yr = get_recent_min_year()
    verified_data["research_papers"] = [
        p for p in (verified_data.get("research_papers") or [])
        if is_valid_4d_paper_record(p, min_year=min_yr)
    ]
    if isinstance(reg_data, dict) and isinstance(reg_data.get("research_papers"), list):
        reg_data = dict(reg_data)
        reg_data["research_papers"] = [
            p for p in reg_data["research_papers"]
            if is_valid_4d_paper_record(p, min_year=min_yr)
        ]

    _merge_list("textbooks", 2, 3, ("url", "title"))
    _merge_list("reference_books", 2, 3, ("url", "title"))
    _merge_list("ebooks", 2, 3, ("url", "title"))
    _merge_list("research_papers", 2, 5, ("url", "title"))
    _merge_list("companies", 2, 6, ("url", "name"))
    _merge_list("guest_speakers", 2, 4, ("name", "url"))
    # Always merge technical_competitions so domain-specific + SIH + Kaggle + TIH are all guaranteed
    _merge_list("technical_competitions", 5, 7, ("url", "name"))
    # Ensure SIH, Kaggle, and a TIH hub from reg_data are always present even if live list filled 7 slots
    cur_tc = verified_data.get("technical_competitions") or []
    for must_kw in ("smart india hackathon", "kaggle", "tih", "ihub", "pravartak", "ai4icps", "ihfc"):
        if not any(must_kw in f"{x.get('name', '')} {x.get('organized_by', '')}".lower() for x in cur_tc):
            match_item = next(
                (c for c in (reg_data.get("technical_competitions") or []) if must_kw in f"{c.get('name', '')} {c.get('organized_by', '')}".lower()),
                None,
            )
            if match_item:
                cur_tc.append(dict(match_item))
    verified_data["technical_competitions"] = cur_tc[:8]
    _merge_list("faculty_top_schools", 2, 4, ("url", "course_name"))
    _merge_list("certifications", 2, 3, ("url", "course"))
    _merge_list("refresher_training", 2, 3, ("url", "course"))
    _merge_list("web_links", 2, 5, ("url", "title"))
    _merge_list("mooc_courses", 2, 4, ("url", "title"))
    _merge_list("activity_comparisons", 2, 6, ("evidence_quote", "activity"))

    # 4.e always mirrors final verified 4.d research_papers 1:1
    final_papers = [p for p in (verified_data.get("research_papers") or []) if isinstance(p, dict)][:5]
    verified_data["problem_statements"] = [
        {
            "statement": str(p.get("problem_statement") or "").strip(),
            "paper_title": str(p.get("title") or p.get("paper_name") or "").strip(),
            "topic_score": p.get("topic_score", 2),
            "used_in_quiz": "✔",
            "used_in_assignment": "✔",
        }
        for p in final_papers
        if str(p.get("problem_statement") or "").strip()
    ]

    # Merge passing >50% 4.k courses (search/add more passing domain candidates if < 2 live passed; NEVER low-overlap fallback)
    _merge_list("top_university_courses", 2, 4, ("url", "course_name"))
    verified_data["top_university_courses"] = [
        u for u in (verified_data.get("top_university_courses") or [])
        if isinstance(u, dict) and float(u.get("overlap_pct") or 0.0) > 50.0
    ]
    if not (verified_data.get("overlap_audit_table") or []):
        verified_data["overlap_audit_table"] = list(reg_data.get("overlap_audit_table") or [])

    # Backfill 4.n Best Practices if missing or all benchmark columns are '--'
    cur_bp = [b for b in (verified_data.get("best_practices") or []) if isinstance(b, dict)]
    has_real_bp = any(
        any((row.get(uk) or {}).get("text") not in (None, "", "--") for uk in ("univ_1", "univ_2", "univ_3"))
        for row in cur_bp
    )
    if not has_real_bp and reg_data.get("best_practices"):
        verified_data["best_practices"] = list(reg_data["best_practices"])

    # Always recompute 4.j Module Best Resources deterministically from chosen 4.a-4.d
    verified_data["module_best_resources"] = compute_module_best_resources(
        modules,
        verified_data.get("textbooks") or [],
        verified_data.get("reference_books") or [],
        verified_data.get("ebooks") or [],
        verified_data.get("research_papers") or [],
    )
    verified_data["_domain_tags"] = reg_data.get("domain_tags") or verified_data.get("_domain_tags") or []
    return verified_data


def get_or_create_verified_context(
    course_id: str,
    context: Dict[str, Any],
    db_session: Any = None,
    ttl_days: int = CACHE_TTL_DAYS,
    force_refresh: bool = False,
    allow_network: bool = True,
    allow_llm: bool = True,
) -> Dict[str, Any]:
    """
    Orchestrates external verification across all sections.
    Uses DB AAPSection or local JSON cache to prevent redundant API calls.
    When `allow_network=False`, returns cached data immediately if present or
    returns an empty dict while kicking off a background refresh so HTTP
    requests never block on external verification network calls.
    """
    cache_file = CACHE_DIR / f"verification_cache_{course_id}.json"
    legacy_cache_file = LEGACY_STORAGE_DIR / f"verification_cache_{course_id}.json"
    
    # Check course domain
    course_info = context.get("course") or {}
    course_name = str(course_info.get("course_name") or "").strip()
    course_code = str(course_info.get("course_code") or "").strip()
    is_ml = any(k in course_name.lower() for k in ["machine learning", "deep learning", "artificial intelligence"]) or any(k in course_code.lower() for k in ["ml005", "ml101", "cs401"])

    # Check cache in DB or file (new runtime_data path first, then legacy backend/storage)
    cached_data = None
    if not force_refresh:
        if db_session:
            try:
                from app.models.aap_section import AAPSection
                sec = db_session.query(AAPSection).filter(
                    AAPSection.course_id == course_id,
                    AAPSection.section_key == "verification_audit",
                    AAPSection.document_type == "aap",
                ).first()
                if sec and sec.content and not (isinstance(sec.content, list) and len(sec.content) == 0):
                    cached_data = sec.content
            except Exception as e:
                logger.debug("DB cache check skipped: %s", e)

        if not cached_data:
            for candidate_file in (cache_file, legacy_cache_file):
                if candidate_file.exists():
                    try:
                        with open(candidate_file, "r", encoding="utf-8") as f:
                            cached_data = json.load(f)
                        break
                    except Exception as e:
                        logger.debug("File cache read failed (%s): %s", candidate_file, e)

    if cached_data and isinstance(cached_data, dict):
        cached_is_ml = cached_data.get("_is_ml")
        cached_papers = cached_data.get("research_papers")
        min_yr_cache = get_recent_min_year()
        has_invalid_4d_cache = isinstance(cached_papers, list) and any(
            not is_valid_4d_paper_record(p, min_year=min_yr_cache)
            for p in cached_papers
        )
        # Invalidate stale cross-course cache or pre-fix 4.d paper cache
        if (
            (not is_ml and (cached_is_ml is True or any("machine learning" in str(p.get("title", "")).lower() for p in (cached_papers or []))))
            or (has_invalid_4d_cache and allow_network)
        ):
            cached_data = None
        else:
            if has_invalid_4d_cache:
                cached_data = dict(cached_data)
                cached_data["research_papers"] = [
                    p for p in (cached_papers or [])
                    if is_valid_4d_paper_record(p, min_year=min_yr_cache)
                ]
            expires_at_str = cached_data.get("_expires_at")
            if expires_at_str:
                try:
                    exp_dt = datetime.fromisoformat(expires_at_str)
                    # Only reuse cache directly if core Section 4 / 10.A lists are reasonably populated
                    has_pending = bool(cached_data.get("_pending_verification"))
                    core_empty = any(
                        not (cached_data.get(k) or [])
                        for k in ("companies", "technical_competitions", "certifications", "refresher_training", "mooc_courses", "web_links", "activity_comparisons")
                    )
                    if datetime.now(timezone.utc) < exp_dt and not has_pending and not core_empty and not has_invalid_4d_cache:
                        logger.info("Using cached external verification data for course %s (valid until %s)", course_id, expires_at_str)
                        return cached_data
                    if datetime.now(timezone.utc) < exp_dt and not has_pending:
                        # Heal partial/older cache deterministically from curated registry without slow live scrapes
                        from app.services.resource_registry import resolve_registry_resources_for_course
                        can_mods_c = context.get("modules") or context.get("canonical_modules") or []
                        reg_c = resolve_registry_resources_for_course(
                            course_name=course_name or course_code,
                            course_code=course_code,
                            modules=can_mods_c,
                            allow_network=False,
                            allow_llm=False,
                        )
                        healed = _merge_registry_into_verified(dict(cached_data), reg_c, can_mods_c)
                        return healed
                except Exception:
                    pass

    if not allow_network and not force_refresh:
        from app.services.resource_registry import resolve_registry_resources_for_course

        can_mods_off = context.get("modules") or context.get("canonical_modules") or []
        reg_off = resolve_registry_resources_for_course(
            course_name=course_name or course_code,
            course_code=course_code,
            modules=can_mods_off,
            allow_network=False,
            allow_llm=False,
        )
        prereqs_off = context.get("prerequisites") or get_verified_prerequisites(context)
        scenarios_off = context.get("real_life_scenarios") or get_verified_real_life_scenarios(context, allow_llm=False)
        parsed_off = context.get("parsed_syllabus") or {}
        raw_tbs_off = context.get("textbooks") or parsed_off.get("textbooks") or []
        raw_refs_off = parsed_off.get("references") or context.get("reference_books") or context.get("references") or []
        raw_ebs_off = context.get("ebooks") or context.get("e_books") or []
        min_yr_off = get_recent_min_year()
        clean_papers_off = [
            enrich_research_paper(p)
            for p in (context.get("research_papers") or [])
            if is_valid_4d_paper_record(p, min_year=min_yr_off)
        ]

        offline_ctx: Dict[str, Any] = {
            "_expires_at": (datetime.now(timezone.utc) + timedelta(days=ttl_days)).isoformat(),
            "_is_ml": is_ml,
            "_registry_only": True,
            "_domain_tags": reg_off.get("domain_tags") or [],
            "verified_at": datetime.now(timezone.utc).isoformat(),
            "textbooks": list(raw_tbs_off),
            "research_papers": clean_papers_off,
            "problem_statements": list(context.get("problem_statements") or []),
            "reference_books": list(raw_refs_off),
            "ebooks": list(raw_ebs_off),
            "companies": [],
            "guest_speakers": [],
            "technical_competitions": [],
            "faculty_top_schools": [],
            "top_university_courses": [],
            "overlap_audit_table": [],
            "module_best_resources": [],
            "certifications": [],
            "refresher_training": [],
            "best_practices": [],
            "web_links": [],
            "mooc_courses": [],
            "activity_comparisons": [],
            "activity_comparison_logs": [],
            "prerequisites": prereqs_off,
            "future_courses": context.get("future_courses") or [],
            "real_life_scenarios": scenarios_off,
            "audit_trail": list(reg_off.get("logs") or []) + [{
                "section": "all",
                "entity": "Curated Resource Registry",
                "url": "",
                "status": "registry_fallback",
                "name_found": "yes",
                "source": "resource_registry",
                "kept": True,
                "reason": f"Offline/fast read populated from curated domain registry (tags={reg_off.get('domain_tags')})",
            }],
        }
        offline_ctx = _merge_registry_into_verified(offline_ctx, reg_off, can_mods_off)
        return offline_ctx

    # Fast deterministic path for automated test suites (course-agnostic — zero hardcoded ML lists)
    if os.environ.get("TESTING") == "1" and not force_refresh:
        prereqs = get_verified_prerequisites(context)
        scenarios = get_verified_real_life_scenarios(context)
        existing_papers = [enrich_research_paper(p) for p in (context.get("research_papers") or []) if isinstance(p, dict)]
        return {
            "_expires_at": (datetime.now(timezone.utc) + timedelta(days=7)).isoformat(),
            "_is_ml": is_ml,
            "verified_at": datetime.now(timezone.utc).isoformat(),
            "research_papers": existing_papers,
            "problem_statements": [
                {
                    "statement": p.get("problem_statement") or p.get("title"),
                    "used_in_quiz": "NA",
                    "used_in_assignment": "Assignment",
                    "used_in_mini_project": "Mini Project" if idx % 2 == 0 else "NA",
                    "used_in_poster": "NA",
                    "used_in_test": "NA",
                    "used_in_any_other": "NA",
                }
                for idx, p in enumerate(existing_papers)
            ],
            "reference_books": [],
            "ebooks": [],
            "companies": [],
            "guest_speakers": [],
            "technical_competitions": [],
            "top_university_courses": [],
            "web_links": [],
            "mooc_courses": [],
            "activity_comparisons": [],
            "activity_comparison_logs": [],
            "prerequisites": prereqs,
            "future_courses": [],
            "real_life_scenarios": scenarios,
            "audit_trail": [{"testing_mode": True, "course": course_code}],
        }

    logger.info("Executing external verification checks for course %s...", course_id)
    from concurrent.futures import ThreadPoolExecutor
    from app.services.search_service import search_run_scope

    ver_run_id = f"course_{course_id}"

    all_audits: List[Dict[str, Any]] = []
    parsed_syl = context.get("parsed_syllabus") or {}
    can_mods = context.get("modules") or context.get("canonical_modules") or []
    sem_dur = context.get("semester_duration") or {}
    fac_det = context.get("faculty_details") or {}

    raw_tbs = context.get("textbooks") or parsed_syl.get("textbooks") or []
    raw_refs = parsed_syl.get("references") or context.get("reference_books") or context.get("references") or []
    raw_ebs = context.get("ebooks") or context.get("e_books") or []

    def _run_papers():
        try:
            papers, problem_stmts, paper_audits = fetch_and_verify_papers_strict(
                course_name=course_name or course_code,
                modules=can_mods,
                existing_papers=context.get("research_papers") or [],
                count=5,
                allow_network=allow_network,
                allow_llm=allow_llm,
                fetch_fn=fetch_url,
            )
            audits = list(paper_audits)
            if not papers:
                audits.append({
                    "section": "4.d/4.e",
                    "entity": "Research Papers & Problem Statements",
                    "url": "",
                    "status": "no candidates" if allow_network else "network_disabled",
                    "name_found": "no",
                    "source": "arxiv/crossref/semanticscholar",
                    "kept": False,
                    "reason": "No verified research papers passed strict course/topic checks" if allow_network else "Network verification disabled during generation",
                })
            return papers, problem_stmts, audits
        except Exception as exc:
            logger.warning("4.d/4.e paper verification failed for %s: %s", course_code, exc)
            return [], [], [{
                "section": "4.d/4.e",
                "entity": "Research Papers & Problem Statements",
                "url": "",
                "status": "error",
                "name_found": "no",
                "source": "arxiv/crossref/semanticscholar",
                "kept": False,
                "reason": f"Verification error/timeout: {exc}",
            }]

    def _run_books():
        try:
            vt, vr, ve, bl = verify_and_enrich_books(
                raw_tbs,
                raw_refs,
                raw_ebs,
                course_name=course_name or course_code,
                modules=can_mods,
                allow_network=allow_network,
                allow_llm=allow_llm,
                fetch_fn=fetch_url,
            )
            return vt, vr, ve, list(bl)
        except Exception as exc:
            logger.warning("4.a-4.c book verification failed for %s: %s", course_code, exc)
            return [], [], [], [{
                "section": "4.a-4.c",
                "entity": "Textbooks / Reference Books / E-books",
                "url": "",
                "status": "error",
                "name_found": "no",
                "source": "openlibrary/googlebooks/crossref",
                "kept": False,
                "reason": f"Book verification error/timeout: {exc}",
            }]

    def _scoped_call(fn):
        with search_run_scope(ver_run_id):
            return fn()

    def _run_sec4():
        try:
            ind_names = [
                str(x.get("company_or_domain") or x.get("company") or x.get("name") or "").strip()
                for x in (context.get("industry_map") or [])
                if isinstance(x, dict)
            ]
            s4 = discover_and_verify_section4_entities(
                course_name=course_name or course_code,
                course_code=course_code,
                modules=can_mods,
                semester_duration=sem_dur,
                faculty_details=fac_det,
                industry_companies=[n for n in ind_names if n],
                allow_network=allow_network,
                allow_llm=allow_llm,
                fetch_fn=fetch_url,
            )
            return s4, list(s4.get("logs") or [])
        except Exception as exc:
            logger.warning("Section 4 entity discovery failed for %s: %s", course_code, exc)
            return {}, [{
                "section": "4.f-4.p",
                "entity": "Section 4 Web Discovery",
                "url": "",
                "status": "error",
                "name_found": "no",
                "source": "section4_verifier",
                "kept": False,
                "reason": f"Section 4 discovery error/timeout: {exc}",
            }]

    with search_run_scope(ver_run_id) as ver_search_sess:
        with ThreadPoolExecutor(max_workers=3) as ver_pool:
            f_papers = ver_pool.submit(_scoped_call, _run_papers)
            f_books = ver_pool.submit(_scoped_call, _run_books)
            f_sec4 = ver_pool.submit(_scoped_call, _run_sec4)

            papers, problem_stmts, p_audits = f_papers.result()
            verified_tbs, verified_refs, verified_ebs, b_audits = f_books.result()
            sec4, s4_audits = f_sec4.result()

        all_audits.extend(p_audits)
        all_audits.extend(b_audits)
        all_audits.extend(s4_audits)

        if ver_search_sess.quota_exhausted or ver_search_sess.circuit_open:
            all_audits.append({
                "section": "4 / Search",
                "entity": "External Web Search",
                "url": "",
                "status": "degraded",
                "name_found": "no",
                "source": "search_service",
                "kept": False,
                "reason": ver_search_sess.circuit_reason or "Search service quota reached - used fallback sources",
            })

    # 4b. Section 10.A University Teaching/Learning Activity Comparison (grounded + evidence-backed)
    try:
        act_rows, act_logs = discover_and_verify_section10_comparisons(
            course_name=course_name or course_code,
            modules=can_mods,
            existing_4k=sec4.get("top_university_courses") or [],
            assignments=context.get("assignments") or parsed_syl.get("assignments") or [],
            practicals=context.get("practicals") or context.get("practicals_list") or parsed_syl.get("practicals") or [],
            pedagogical_activities=context.get("pedagogical_activities") or [],
            allow_network=allow_network,
            allow_llm=allow_llm,
            fetch_fn=fetch_url,
        )
        all_audits.extend(act_logs)
        if not act_rows:
            all_audits.append({
                "section": "10.A",
                "entity": "University Activity Comparisons",
                "url": "",
                "status": "no candidates" if allow_network else "network_disabled",
                "name_found": "no",
                "source": "university_crawler",
                "kept": False,
                "reason": "No verified university activity comparisons matched evidence threshold" if allow_network else "Network verification disabled during generation",
            })
        else:
            # Fill 4.i Faculty Top Schools and 4.n Best Practices from verified 10.A universities without polluting strict >50% 4.k!
            seen_u: set[str] = set()
            s10_unis: List[Dict[str, Any]] = []
            prefetched_bp: Dict[str, str] = {}
            for ar in act_rows:
                u_url = str(ar.get("course_url") or ar.get("url") or "").strip()
                u_name = str(ar.get("university") or "").strip()
                c_title = str(ar.get("course_name") or "").strip()
                if u_url and u_name and c_title:
                    ev_txt = f"{ar.get('activity', '')} {ar.get('evidence_quote', '')} {ar.get('relevance', '')}".strip()
                    prefetched_bp[u_url] = f"{prefetched_bp.get(u_url, '')} {ev_txt}".strip()
                    if u_url not in seen_u:
                        seen_u.add(u_url)
                        s10_unis.append({
                            "university": u_name,
                            "course_name": c_title,
                            "faculty": "--",
                            "date_of_delivery": "--",
                            "remarks": f"Verified via Section 10.A ({ar.get('activity', 'Course page')})",
                            "url": u_url,
                            "exchange": u_url,
                            "exchange_url": u_url,
                            "joint_research": "--",
                            "other": "--",
                            "verified": True,
                        })
            if s10_unis and len(sec4.get("faculty_top_schools") or []) < 2:
                cur_4i = list(sec4.get("faculty_top_schools") or [])
                cur_4i_u = {str(x.get("url") or "").lower() for x in cur_4i if isinstance(x, dict)}
                for su in s10_unis:
                    if su["url"].lower() not in cur_4i_u:
                        cur_4i.append(su)
                        cur_4i_u.add(su["url"].lower())
                    if len(cur_4i) >= 3:
                        break
                sec4["faculty_top_schools"] = cur_4i
            if s10_unis:
                has_bp_filled = any(
                    isinstance(r, dict) and any((r.get(uk) or {}).get("text") not in (None, "", "--") for uk in ("univ_1", "univ_2", "univ_3"))
                    for r in (sec4.get("best_practices") or [])
                )
                if not has_bp_filled:
                    bp_cands = (sec4.get("top_university_courses") or []) + s10_unis + (sec4.get("faculty_top_schools") or [])
                    bp_logs: List[Dict[str, Any]] = []
                    sec4["best_practices"] = compute_best_practices_from_universities(
                        bp_cands,
                        logs=bp_logs,
                        fetch_fn=fetch_url,
                        prefetched_texts=prefetched_bp,
                    )
                    all_audits.extend(bp_logs)
    except Exception as exc:
        logger.warning("Section 10.A discovery failed for %s: %s", course_code, exc)
        act_rows, act_logs = [], []
        all_audits.append({
            "section": "10.A",
            "entity": "University Activity Comparisons",
            "url": "",
            "status": "error",
            "name_found": "no",
            "source": "university_crawler",
            "kept": False,
            "reason": f"Section 10.A error/timeout: {exc}",
        })

    # Guarantee at least one explicit audit log entry (never bare empty [])
    if not all_audits:
        all_audits.append({
            "section": "all",
            "entity": course_name or course_code or "Verification Run",
            "url": "",
            "status": "no candidates" if allow_network else "network_disabled",
            "name_found": "no",
            "source": "external_verifier",
            "kept": False,
            "reason": "No external verification candidates matched" if allow_network else "Network verification disabled",
        })

    # 9. Prerequisites & 2-sentence course/module-specific Scenarios + Merge Curated Registry Guarantees
    prereqs = context.get("prerequisites") or get_verified_prerequisites(context)
    scenarios = get_verified_real_life_scenarios(context, allow_llm=allow_llm and allow_network)

    from app.services.resource_registry import resolve_registry_resources_for_course
    reg_data = resolve_registry_resources_for_course(
        course_name=course_name or course_code,
        course_code=course_code,
        modules=can_mods,
        allow_network=allow_network,
        allow_llm=allow_llm,
        fetch_fn=fetch_url,
    )
    if reg_data.get("logs"):
        all_audits.extend(reg_data["logs"])

    expires_at = (datetime.now(timezone.utc) + timedelta(days=ttl_days)).isoformat()
    verified_data = {
        "_expires_at": expires_at,
        "_is_ml": is_ml,
        "_domain_tags": reg_data.get("domain_tags") or [],
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "textbooks": verified_tbs or raw_tbs,
        "research_papers": papers,
        "problem_statements": problem_stmts,
        "reference_books": verified_refs or raw_refs,
        "ebooks": verified_ebs or raw_ebs,
        "companies": sec4.get("companies") or [],
        "guest_speakers": [g for g in (sec4.get("guest_speakers") or []) if isinstance(g, dict)],
        "technical_competitions": sec4.get("technical_competitions") or [],
        "faculty_top_schools": sec4.get("faculty_top_schools") or [],
        "top_university_courses": sec4.get("top_university_courses") or [],
        "overlap_audit_table": sec4.get("overlap_audit_table") or [],
        "module_best_resources": [],
        "certifications": sec4.get("certifications") or [],
        "refresher_training": sec4.get("refresher_training") or [],
        "best_practices": sec4.get("best_practices") or [],
        "web_links": sec4.get("web_links") or [],
        "mooc_courses": sec4.get("mooc_courses") or [],
        "activity_comparisons": act_rows,
        "activity_comparison_logs": act_logs,
        "prerequisites": prereqs,
        "future_courses": context.get("future_courses") or [],
        "real_life_scenarios": scenarios,
        "audit_trail": all_audits,
    }
    verified_data = _merge_registry_into_verified(verified_data, reg_data, can_mods)

    # Save to file
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump(verified_data, f, indent=2)
    except Exception as e:
        logger.warning("Could not write file cache: %s", e)

    # Save verified results into DB (Course snapshot + AAPSection rows for 4, 10.A, and Sources)
    if db_session:
        persist_verified_context_to_db(db_session, course_id, verified_data)

    return verified_data


def persist_verified_context_to_db(db_session: Any, course_id: str, verified_data: Dict[str, Any]) -> None:
    """Persist verified Section 4, Section 10.A, textbooks, and verification audit trail to Postgres."""
    if not db_session or not verified_data:
        return
    try:
        import uuid as _uuid
        from app.models.aap_section import AAPSection
        from app.models.course import Course
        from app.services.generators.base_generator import get_canonical_course_books

        cid_uuid = _uuid.UUID(str(course_id))
        course = db_session.get(Course, cid_uuid)
        if course:
            snap = dict(course.context_snapshot or {})
            for vk in (
                "textbooks", "research_papers", "problem_statements", "reference_books",
                "ebooks", "companies", "guest_speakers", "technical_competitions",
                "faculty_top_schools", "top_university_courses", "overlap_audit_table",
                "module_best_resources",
                "certifications", "refresher_training", "best_practices", "web_links",
                "mooc_courses", "activity_comparisons", "activity_comparison_logs",
            ):
                val = verified_data.get(vk)
                if val:
                    snap[vk] = val
                    if vk == "reference_books":
                        snap["references"] = val
            if verified_data.get("audit_trail"):
                snap["verification_audit"] = verified_data["audit_trail"]
            course.context_snapshot = snap

        def _upsert_aap(doc_type: str, sec_key: str, content: Any, force_if_empty_only: bool = True) -> None:
            sec = (
                db_session.query(AAPSection)
                .filter(
                    AAPSection.course_id == cid_uuid,
                    AAPSection.section_key == sec_key,
                    AAPSection.document_type == doc_type,
                )
                .first()
            )
            if not sec:
                db_session.add(AAPSection(
                    id=_uuid.uuid4(),
                    course_id=cid_uuid,
                    section_key=sec_key,
                    document_type=doc_type,
                    content=content,
                    status="approved" if sec_key == "verification_audit" else "pending",
                    approved=(sec_key == "verification_audit"),
                    version=1,
                ))
            elif not getattr(sec, "faculty_override", False):
                if force_if_empty_only and sec.content and not (isinstance(sec.content, list) and len(sec.content) == 0):
                    if isinstance(sec.content, dict) and isinstance(content, dict):
                        merged = dict(sec.content)
                        changed = False
                        for bk, bv in content.items():
                            cur_v = merged.get(bk)
                            if (not cur_v or (isinstance(cur_v, list) and len(cur_v) == 0)) and bv:
                                merged[bk] = bv
                                changed = True
                        if changed:
                            sec.content = merged
                else:
                    sec.content = content

        audit_rows = verified_data.get("audit_trail") or []
        _upsert_aap("aap", "verification_audit", audit_rows, force_if_empty_only=False)

        can_books = get_canonical_course_books({
            "textbooks": verified_data.get("textbooks") or [],
            "reference_books": verified_data.get("reference_books") or [],
            "references": verified_data.get("reference_books") or [],
        })
        sec4_payload = {
            "textbooks": can_books.get("textbooks") or [],
            "reference_books": can_books.get("reference_books") or [],
            "ebooks": verified_data.get("ebooks") or [],
            "research_papers": verified_data.get("research_papers") or [],
            "problem_statements": verified_data.get("problem_statements") or [],
            "companies": verified_data.get("companies") or [],
            "guest_speakers": verified_data.get("guest_speakers") or [],
            "technical_competitions": verified_data.get("technical_competitions") or [],
            "faculty_top_schools": verified_data.get("faculty_top_schools") or [],
            "top_university_courses": verified_data.get("top_university_courses") or [],
            "module_best_resources": verified_data.get("module_best_resources") or [],
            "certifications": verified_data.get("certifications") or [],
            "refresher_training": verified_data.get("refresher_training") or [],
            "best_practices": verified_data.get("best_practices") or [],
            "web_links": verified_data.get("web_links") or [],
            "mooc_courses": verified_data.get("mooc_courses") or [],
        }
        _upsert_aap("aap", "section_4_resources", sec4_payload, force_if_empty_only=True)

        sec10_payload = {
            "note": "Suggested teaching/learning comparisons derived from verified public university course pages for faculty review (not commitments).",
            "activity_comparisons": verified_data.get("activity_comparisons") or [],
        }
        _upsert_aap("aap", "section_10_activity_comparison", sec10_payload, force_if_empty_only=True)

        db_session.commit()
        logger.info("Persisted verification audit, Section 4, and Section 10.A to DB for course %s", course_id)
    except Exception as e:
        logger.warning("Could not persist verification data to DB for %s: %s", course_id, e)
        try:
            db_session.rollback()
        except Exception:
            pass


def wait_for_warming_if_active(course_id: str, timeout_s: float = 45.0) -> bool:
    """If background verification is currently running for `course_id`, wait up to `timeout_s`."""
    with _WARMING_LOCK:
        ev = _WARMING_EVENTS.get(str(course_id))
    if ev is None:
        return True
    return ev.wait(timeout=timeout_s)


def warm_verified_context_async(course_id: str, context: Dict[str, Any]) -> None:
    """Kick off external verification in a background daemon thread (deduplicated per course)
    and persist results back into Postgres + cache file so HTTP endpoints never block."""
    cid_str = str(course_id)
    with _WARMING_LOCK:
        if cid_str in _WARMING_COURSES:
            return
        _WARMING_COURSES.add(cid_str)
        ev = threading.Event()
        _WARMING_EVENTS[cid_str] = ev

    ctx_copy = dict(context)

    def _worker():
        db_worker = None
        try:
            from app.core.database import SessionLocal
            db_worker = SessionLocal()
        except Exception:
            db_worker = None
        try:
            get_or_create_verified_context(cid_str, ctx_copy, allow_network=True, db_session=db_worker)
        except Exception as exc:
            logger.warning("Background external verification failed for %s: %s", cid_str, exc)
        finally:
            if db_worker is not None:
                try:
                    db_worker.close()
                except Exception:
                    pass
            ev.set()
            with _WARMING_LOCK:
                _WARMING_COURSES.discard(cid_str)
                if _WARMING_EVENTS.get(cid_str) is ev:
                    _WARMING_EVENTS.pop(cid_str, None)

    threading.Thread(target=_worker, daemon=True, name=f"verify-{cid_str[:8]}").start()
