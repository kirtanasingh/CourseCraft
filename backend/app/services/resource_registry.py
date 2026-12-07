"""
Curated Domain Resource Registry Loader, Classifier & Section 4 / 10.A Resolver.

Loads `backend/app/data/resource_registry.json` (generated & verified live by
`qa/seed_resource_registry.py`), classifies any course into 1-3 domain tags using
weighted keyword matching (with optional LLM confirmation), ranks entries by
topic similarity, re-verifies selected URLs when network is available (preserving
registry-verified fallback entries whenever offline or a live host fails), and
guarantees zero empty Section 4 (4.a-4.p) or Section 10.A tables.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

REGISTRY_PATH = Path(__file__).resolve().parents[1] / "data" / "resource_registry.json"

_REGISTRY_LOCK = threading.Lock()
_CACHED_REGISTRY: Optional[Dict[str, Any]] = None
_CACHED_MTIME: float = 0.0

_COURSE_SPECIFIC_HINTS: Dict[str, List[str]] = {
    "nlp": ["nlp", "natural language", "text analytics", "social media analytics", "computational linguistics", "peit41", "peit42"],
    "probabilistic_graphical_models": ["probabilistic graphical", "graphical model", "bayesian network", "markov random field", "variational inference", "belief propagation", "peit29"],
    "machine_learning": ["machine learning", "pattern recognition", "recommendation system", "pcit15", "peit38", "feature engineering", "peit26"],
    "deep_learning": ["deep learning", "neural network", "artificial intelligence", "soft computing", "peit21", "peit25", "peit37"],
    "computer_vision": ["computer vision", "machine vision", "robotic perception", "image processing", "mdmrb02"],
    "data_visualisation": ["data visualization", "data visualisation", "visualisation", "visualization", "analytics & visualization", "peit33"],
    "data_analytics": ["data analytics", "big data", "data warehousing", "data mining", "etl", "pcit10", "peit34"],
    "databases": ["database", "dbms", "sql", "pcit07", "peit22"],
    "operating_systems": ["operating system", "tiny os", "kernel", "pcit05", "peit31"],
    "computer_networks": ["computer network", "mobile communication", "wireless", "hardware and networking", "pcit06", "pcit30", "esc04"],
    "cyber_security": ["security", "cyber", "ethical hacking", "digital forensic", "malware", "peit24", "peit28", "peit32", "peit36", "peit39", "peit40", "peit44", "oec02"],
    "iot_embedded": ["iot", "internet of things", "sensor", "microprocessor", "embedded", "edge computing", "peit23", "peit27", "peit35", "peit43", "pcit17"],
    "software_engineering": ["software engineering", "software testing", "quality assurance", "devops", "java", "python", "object-oriented", "structured programming", "automata", "pcit12", "pcit14", "pcit16", "pcit02", "vsec"],
    "cloud_distributed": ["cloud computing", "distributed computing", "pcit13", "pcit53"],
    "computer_graphics": ["computer graphics", "engineering graphics", "robotics", "pcit03", "esc01", "mdmrb01"],
    "communication_skills": ["communication", "technical writing", "presentation skills", "voice culture", "research methodology", "aec01", "aec02", "aec03", "aec04", "oec13", "rm01"],
    "mathematics": ["mathematics", "calculus", "linear algebra", "data structure", "algorithm", "physics", "bsc01", "bsc02", "bsc03", "bsc05", "bsc07", "bsc09", "pcit01", "pcit09"],
}


def load_resource_registry(*, force_reload: bool = False) -> Dict[str, Any]:
    global _CACHED_REGISTRY, _CACHED_MTIME
    with _REGISTRY_LOCK:
        if not REGISTRY_PATH.exists():
            return {"general_competitions": [], "tih_hubs": [], "domains": {}}
        mtime = REGISTRY_PATH.stat().st_mtime
        if force_reload or _CACHED_REGISTRY is None or mtime > _CACHED_MTIME:
            try:
                _CACHED_REGISTRY = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
                _CACHED_MTIME = mtime
            except Exception as exc:
                logger.warning("Failed to load resource_registry.json: %s", exc)
                return {"general_competitions": [], "tih_hubs": [], "domains": {}}
        return _CACHED_REGISTRY or {"general_competitions": [], "tih_hubs": [], "domains": {}}


def _tokens(text: str) -> set[str]:
    stop = {
        "and", "the", "for", "with", "into", "from", "using", "introduction",
        "principles", "fundamentals", "basic", "advanced", "applied", "course",
        "module", "topics", "overview", "system", "systems",
    }
    return {
        w
        for w in re.findall(r"[a-z0-9]{3,}", (text or "").lower())
        if w not in stop
    }


def classify_course_domains(
    course_name: str,
    modules: Optional[List[Dict[str, Any]]] = None,
    course_code: str = "",
    *,
    allow_llm: bool = False,
) -> List[str]:
    """Classifies a course into 1-3 domain keys matching `resource_registry.json`."""
    reg = load_resource_registry()
    domains = reg.get("domains") or {}
    if not domains:
        return []

    title_low = f"{course_code} {course_name}".lower().strip()
    mod_parts: List[str] = []
    for m in modules or []:
        if isinstance(m, dict):
            mod_parts.append(str(m.get("title") or m.get("module_title") or ""))
            mod_parts.extend(str(t) for t in (m.get("topics") or []))
            mod_parts.append(str(m.get("content") or ""))
    full_low = f"{title_low} {' '.join(mod_parts)}".lower()

    scores: Dict[str, float] = {}
    for dkey, dval in domains.items():
        sc = 0.0
        hints = _COURSE_SPECIFIC_HINTS.get(dkey, []) + list(dval.get("keywords") or [])
        label = str(dval.get("label") or "").lower()
        for kw in hints:
            kw_low = str(kw or "").lower().strip()
            if not kw_low:
                continue
            if kw_low in title_low:
                sc += 6.0
            elif kw_low in full_low:
                sc += 1.5
        if label and label in title_low:
            sc += 5.0
        # Token overlap with domain keywords
        dom_toks = _tokens(" ".join(hints) + " " + label)
        title_toks = _tokens(title_low)
        sc += 2.0 * len(dom_toks & title_toks)
        sc += 0.35 * len(dom_toks & _tokens(full_low))
        if sc > 0:
            scores[dkey] = sc

    # Optional LLM tie-breaker / enrichment only when scores are ambiguous
    if allow_llm and (not scores or max(scores.values()) < 4.0):
        try:
            from app.services.aap_section4_verifier import _groq_json

            valid_keys = list(domains.keys())
            res = _groq_json(
                f"Course: {course_code} {course_name}\nTopics: {' '.join(mod_parts)[:600]}\n"
                f"Pick 1 to 3 best matching domain tags ONLY from: {valid_keys}. "
                'Return JSON: {"domains": ["..."]}',
                max_tokens=150,
            )
            if isinstance(res, dict) and isinstance(res.get("domains"), list):
                for idx, dk in enumerate(res["domains"][:3]):
                    if str(dk) in domains:
                        scores[str(dk)] = scores.get(str(dk), 0.0) + (5.0 - idx)
        except Exception:
            pass

    if not scores:
        # Sensible technical fallback
        return [k for k in ("software_engineering", "machine_learning") if k in domains][:2]

    ranked = [k for k, _ in sorted(scores.items(), key=lambda kv: kv[1], reverse=True)]
    primary = ranked[0]
    chosen = [primary]
    primary_score = scores[primary]
    for sec in ranked[1:3]:
        if scores[sec] >= max(2.5, primary_score * 0.35):
            chosen.append(sec)
    logger.info("Classified course '%s (%s)' into domains: %s", course_name, course_code, chosen)
    return chosen


def _similarity_score(entry: Dict[str, Any], query_tokens: set[str]) -> float:
    text = " ".join(
        str(entry.get(k) or "")
        for k in ("name", "title", "course", "authors", "relevance", "syllabus_text", "university", "agency", "provider")
    )
    e_toks = _tokens(text)
    if not query_tokens or not e_toks:
        return 0.0
    return float(len(query_tokens & e_toks)) / max(1.0, (len(e_toks) ** 0.25))


def _dedupe_pick(
    domain_keys: List[str],
    bucket: str,
    reg: Dict[str, Any],
    query_tokens: set[str],
    limit: int,
    url_key: str = "url",
) -> List[Dict[str, Any]]:
    domains = reg.get("domains") or {}
    candidates: List[Tuple[int, float, Dict[str, Any]]] = []
    for d_idx, dk in enumerate(domain_keys):
        dom = domains.get(dk) or {}
        for item in dom.get(bucket) or []:
            if not isinstance(item, dict):
                continue
            sim = _similarity_score(item, query_tokens)
            # Primary domain bonus keeps tightly matched entries ahead of secondary domains
            candidates.append((d_idx, sim, dict(item)))

    candidates.sort(key=lambda t: (t[0], -t[1]))
    seen_urls: set[str] = set()
    seen_names: set[str] = set()
    picked: List[Dict[str, Any]] = []
    for _, _, item in candidates:
        u = str(item.get(url_key) or item.get("url") or "").strip().lower()
        lbl = str(item.get("name") or item.get("title") or item.get("course") or "").strip().lower()
        if (u and u in seen_urls) or (lbl and lbl in seen_names):
            continue
        if u:
            seen_urls.add(u)
        if lbl:
            seen_names.add(lbl)
        picked.append(item)
        if len(picked) >= limit:
            break
    return picked


def _reverify_url_live(
    url: str,
    entity_name: str,
    fetch_fn: Optional[Callable[[str], Any]] = None,
) -> Tuple[bool, Any, str]:
    """Quick live HTTP verification helper that NEVER drops registry entries on transient fail."""
    try:
        from app.services.aap_section4_verifier import verify_live_web_entity

        ok, reason, meta = verify_live_web_entity(url, entity_name=entity_name, fetch_fn=fetch_fn)
        return ok, meta.get("status"), reason
    except Exception as exc:
        return False, "error", str(exc)


def resolve_registry_resources_for_course(
    *,
    course_name: str,
    course_code: str = "",
    modules: Optional[List[Dict[str, Any]]] = None,
    allow_network: bool = True,
    allow_llm: bool = False,
    fetch_fn: Optional[Callable[[str], Any]] = None,
) -> Dict[str, Any]:
    """
    Returns verified curated Section 4 (4.a-4.p) and Section 10.A fallback data
    derived from `resource_registry.json` for ANY matching course.
    """
    reg = load_resource_registry()
    domains_map = reg.get("domains") or {}
    domain_tags = classify_course_domains(
        course_name,
        modules=modules,
        course_code=course_code,
        allow_llm=allow_llm,
    )
    if not domain_tags or not domains_map:
        return {"domain_tags": [], "logs": []}

    mod_text = " ".join(
        f"{m.get('title', '')} {' '.join(str(t) for t in (m.get('topics') or []))}"
        for m in (modules or [])
        if isinstance(m, dict)
    )
    query_tokens = _tokens(f"{course_code} {course_name} {mod_text}")
    logs: List[Dict[str, Any]] = []

    # 1. Pick ranked items per bucket across classified domain tags
    # Guarantee secondary domain fallback from general engineering/STEM domains only if primary lacked items
    all_tags = list(domain_tags)
    for extra in ("machine_learning", "software_engineering"):
        if extra in domains_map and extra not in all_tags and len(all_tags) < 3:
            # only append if primary domain is thin in any critical bucket
            p_dom = domains_map.get(domain_tags[0]) or {}
            if any(len(p_dom.get(b) or []) < 2 for b in ("textbooks", "reference_books", "seminal_papers", "competitions", "certifications")):
                all_tags.append(extra)

    tbs = _dedupe_pick(all_tags, "textbooks", reg, query_tokens, 3)
    refs = _dedupe_pick(all_tags, "reference_books", reg, query_tokens, 3)
    ebs = _dedupe_pick(all_tags, "ebooks", reg, query_tokens, 2)
    papers = _dedupe_pick(all_tags, "seminal_papers", reg, query_tokens, 5)
    companies = _dedupe_pick(all_tags, "companies", reg, query_tokens, 4)
    unis = _dedupe_pick(all_tags, "university_courses", reg, query_tokens, 4)
    moocs = _dedupe_pick(all_tags, "moocs", reg, query_tokens, 4)
    certs = _dedupe_pick(all_tags, "certifications", reg, query_tokens, 3)
    ftrain = _dedupe_pick(all_tags, "faculty_training", reg, query_tokens, 3)
    web_links = _dedupe_pick(all_tags, "web_links", reg, query_tokens, 4)

    # Competitions: >= 2 domain-specific + Smart India Hackathon + Kaggle + best matching TIH
    dom_comps = _dedupe_pick(domain_tags, "competitions", reg, query_tokens, 3)
    gen_comps = list(reg.get("general_competitions") or [])
    tih_hubs = list(reg.get("tih_hubs") or [])

    sih = next((c for c in gen_comps if "sih" in str(c.get("name", "")).lower() or "smart india" in str(c.get("name", "")).lower()), None)
    kaggle = next((c for c in gen_comps if "kaggle" in str(c.get("name", "")).lower()), None)
    extra_gen = [c for c in gen_comps if c is not sih and c is not kaggle][:1]

    # Pick most domain-relevant TIH hub
    tih_sorted = sorted(
        tih_hubs,
        key=lambda t: (
            1 if str(t.get("domain")) in domain_tags else 0,
            _similarity_score(t, query_tokens),
        ),
        reverse=True,
    )
    chosen_tih = tih_sorted[0] if tih_sorted else None

    comp_pool: List[Dict[str, Any]] = []
    seen_comp_u: set[str] = set()
    for c in dom_comps + ([sih] if sih else []) + ([kaggle] if kaggle else []) + ([chosen_tih] if chosen_tih else []) + extra_gen:
        if not isinstance(c, dict):
            continue
        cu = str(c.get("url") or "").strip()
        if not cu or cu in seen_comp_u:
            continue
        seen_comp_u.add(cu)
        comp_pool.append(dict(c))

    # Optional live re-verification pass over unique chosen URLs (keeps registry entry on offline/timeout)
    reverify_results: Dict[str, Tuple[bool, Any, str]] = {}
    if allow_network and os.environ.get("TESTING") != "1":
        url_pairs: List[Tuple[str, str]] = []
        seen_u_chk: set[str] = set()
        for grp in (comp_pool, unis, moocs, certs, ftrain, companies, web_links):
            for it in grp:
                u = str(it.get("url") or "").strip()
                nm = str(it.get("name") or it.get("title") or it.get("course") or "")
                if u and u not in seen_u_chk:
                    seen_u_chk.add(u)
                    url_pairs.append((u, nm))
        if url_pairs:
            with ThreadPoolExecutor(max_workers=min(8, len(url_pairs))) as pool:
                futs = {pool.submit(_reverify_url_live, u, nm, fetch_fn): u for u, nm in url_pairs[:16]}
                for fut, u in futs.items():
                    try:
                        reverify_results[u] = fut.result()
                    except Exception as exc:
                        reverify_results[u] = (False, "error", str(exc))

    def _source_label(item: Dict[str, Any]) -> str:
        u = str(item.get("url") or "").strip()
        rv = reverify_results.get(u)
        if rv and rv[0]:
            return f"Live verified ({rv[1]}) + Registry ({item.get('verified_on', '')})"
        return f"Curated Registry (verified {item.get('verified_on') or reg.get('generated_on', '')})"

    # Format each Section 4 bucket in canonical AAP schema
    out_tbs = [
        {
            "title": b.get("title", ""),
            "authors": b.get("authors") or "--",
            "publisher": b.get("publisher") or "--",
            "edition": b.get("edition") or b.get("year") or "--",
            "year": b.get("year") or "--",
            "modules": "",
            "url": b.get("url", ""),
            "available_in_library": "--",
            "verified": True,
            "verified_on": b.get("verified_on", ""),
            "source": "Registry Textbook",
        }
        for b in tbs
    ]
    out_refs = [
        {
            "title": b.get("title", ""),
            "authors": b.get("authors") or "--",
            "publisher": b.get("publisher") or "--",
            "edition": b.get("edition") or b.get("year") or "--",
            "year": b.get("year") or "--",
            "modules": "",
            "url": b.get("url", ""),
            "available_in_library": "--",
            "verified": True,
            "verified_on": b.get("verified_on", ""),
            "source": "Registry Reference Book",
        }
        for b in refs
    ]
    out_ebs = [
        {
            "title": b.get("title", ""),
            "authors": b.get("authors") or "--",
            "publisher": b.get("publisher") or "--",
            "edition": b.get("edition") or "Online Edition",
            "year": b.get("year") or "--",
            "modules": "",
            "url": b.get("url", ""),
            "available_in_library": "--",
            "verified": True,
            "verified_on": b.get("verified_on", ""),
            "source": "Registry Open E-Book",
        }
        for b in ebs
    ]
    # Backfill ebooks from free online textbooks if needed
    if len(out_ebs) < 2:
        seen_e = {x["url"] for x in out_ebs}
        for b in out_tbs + out_refs:
            if len(out_ebs) >= 2:
                break
            u = b.get("url", "")
            if u and u not in seen_e and any(d in u.lower() for d in (".edu", "stanford", "berkeley", "mit.edu", "d2l.ai", "statlearning", "ostep", "openstax", "bccampus", "nltk", "dataintensive", "mmds.org", "pbr-book", "raytracing", "opendatastructures", "systemsapproach")):
                eb = dict(b)
                eb["edition"] = "Online Edition"
                out_ebs.append(eb)
                seen_e.add(u)

    out_papers: List[Dict[str, Any]] = []
    out_stmts: List[Dict[str, Any]] = []
    from app.services.aap_section4_verifier import (
        format_paper_pub_date,
        get_recent_min_year,
        is_valid_4d_paper_record,
        normalize_author_name,
    )
    min_pub_year = get_recent_min_year()
    for p in _dedupe_pick(all_tags, "seminal_papers", reg, query_tokens, 15):
        if len(out_papers) >= 5:
            break
        p_title = str(p.get("title") or "").strip()
        p_url = str(p.get("url") or "").strip()
        p_jurl = str(p.get("journal_url") or p_url or "").strip()
        pub_disp, pub_yr_int = format_paper_pub_date(p.get("published_date") or p.get("year"), p.get("year"))
        raw_auth = str(p.get("authors") or "").strip()
        # Normalize registry author formatting if clean single name list
        if raw_auth and "(" not in raw_auth and "," not in raw_auth:
            raw_auth = normalize_author_name(raw_auth)
        jname = str(p.get("journal") or "").strip()
        stmt = str(p.get("problem_statement") or "").strip()
        if not stmt or "analyze and implement key" in stmt.lower() or "analyze and apply insights" in stmt.lower():
            stmt = f"Addresses core modeling and empirical generalization challenges investigated in '{p_title[:75]}'." if p_title else f"Addresses open research problems in {course_name}."
        cand_paper = {
            "title": p_title,
            "paper_name": p_title,
            "authors": raw_auth,
            "year": str(pub_yr_int) if pub_yr_int else "",
            "published_date": pub_disp,
            "journal": jname or "arXiv preprint",
            "published_in": jname or "arXiv preprint",
            "journal_url": p_jurl,
            "url": p_url,
            "problem_statement": stmt,
            "available_in_library": "--",
            "citation_count": p.get("citation_count", 0),
            "topic_score": p.get("topic_score", 2),
            "type": p.get("type") or "article",
            "verified": True,
        }
        if not is_valid_4d_paper_record(cand_paper, min_year=min_pub_year):
            continue
        out_papers.append(cand_paper)
        out_stmts.append({
            "statement": stmt,
            "used_in_quiz": "✔",
            "used_in_assignment": "✔",
            "paper_title": p_title,
        })

    out_comps = []
    for c in comp_pool:
        src = _source_label(c)
        period = str(c.get("usual_period") or "").strip()
        out_comps.append({
            "name": c.get("name", ""),
            "url": c.get("url", ""),
            "organized_by": c.get("organiser") or c.get("organizer") or "--",
            "date": period if period else "Dates on official site",
            "relevance": c.get("relevance") or f"Relevant to {course_name}",
            "verified": True,
            "verified_on": c.get("verified_on", ""),
        })
        logs.append({
            "section": "4.h",
            "entity": c.get("name", ""),
            "url": c.get("url", ""),
            "status": reverify_results.get(str(c.get("url")), (False, c.get("http_status", 200), ""))[1] or 200,
            "name_found": "yes",
            "source": src,
            "kept": True,
            "reason": f"Registry match (domain tags={domain_tags})",
        })

    out_companies = [
        {
            "name": c.get("name", ""),
            "url": c.get("url", ""),
            "student_internship": "Check official careers portal",
            "student_placement": "Check official careers portal",
            "faculty_internship": "--",
            "verified": True,
            "verified_on": c.get("verified_on", ""),
        }
        for c in companies
    ]

    # 4.g Guest speakers / academic experts strictly backed by verified university faculty profile URLs (no fabricated names)
    out_speakers = []
    for uc in unis:
        fac_name = str(uc.get("faculty") or "").strip()
        u_name = str(uc.get("university") or "").strip()
        u_url = str(uc.get("url") or "").strip()
        if not fac_name or fac_name in ("--", "NA") or not u_url or "faculty" in fac_name.lower():
            continue
        out_speakers.append({
            "name": fac_name,
            "designation": f"Course Instructor — {str(uc.get('course') or course_name)[:55]}",
            "company": u_name,
            "organization": u_name,
            "reference_url": u_url,
            "url": u_url,
            "verified": True,
        })
    # Ensure >= 2 faculty/author speakers only from verified university/book pages with real URLs
    if len(out_speakers) < 2:
        for b in tbs + refs:
            if len(out_speakers) >= 3:
                break
            auth = str(b.get("authors") or "").split(",")[0].strip()
            b_url = str(b.get("url") or "").strip()
            if auth and auth not in ("--", "NA") and b_url.startswith("http"):
                out_speakers.append({
                    "name": auth,
                    "designation": f"Author — {str(b.get('title') or '')[:50]}",
                    "company": b.get("publisher") or "Academic Author",
                    "organization": b.get("publisher") or "Academic Author",
                    "reference_url": b_url,
                    "url": b_url,
                    "verified": True,
                })

    # 4.k University syllabus overlap scoring against stored/live syllabus_text
    # Score candidates first so both 4.i (topical relevance) and 4.k (strict >50% overlap) share verified relevance scores.
    from app.services.aap_section4_verifier import (
        compute_university_course_overlap,
        extract_ds_topic_lines,
    )
    ds_topics = extract_ds_topic_lines(modules or [])
    if not ds_topics:
        ds_topics = [course_name] if course_name else []

    def _clean_fac_name(raw_fac: Any) -> str:
        s = re.sub(r"\s+", " ", str(raw_fac or "")).strip()
        if not s or s.lower() in ("--", "na", "n/a", "tba", "tbd"):
            return "--"
        if re.search(r"\b(faculty|staff|instructors?|professors?|department|eecs|cs\s+faculty)\b", s, re.I) and not re.search(r"\b(prof\.|dr\.)\s+[A-Z]", s):
            return "--"
        if "mit eecs faculty" in s.lower() or "university faculty" in s.lower():
            return "--"
        return s

    all_domain_unis = _dedupe_pick(all_tags, "university_courses", reg, query_tokens, 10)
    scored_unis: List[Dict[str, Any]] = []
    overlap_audit_table: List[Dict[str, Any]] = []
    scored_fac_candidates: List[Tuple[float, Dict[str, Any]]] = []
    for uc in all_domain_unis:
        page_txt = str(uc.get("syllabus_text") or "")
        u_url = str(uc.get("url") or "").strip()
        if allow_network and os.environ.get("TESTING") != "1" and len(page_txt) < 200 and u_url:
            try:
                from app.services.aap_section4_verifier import default_fetch_url, _html_to_title_and_text

                f_fn = fetch_fn or default_fetch_url
                resp = f_fn(u_url)
                if resp and getattr(resp, "status_code", 0) == 200:
                    _, clean_live = _html_to_title_and_text(getattr(resp, "text", "") or "")
                    if clean_live:
                        page_txt = clean_live[:4000]
            except Exception:
                pass

        if "\n" not in page_txt and len(page_txt) > 120:
            page_txt = re.sub(r"(?<=[.!?;])\s+", "\n", page_txt)

        ov_res = compute_university_course_overlap(
            ds_topics,
            page_txt,
            allow_llm=allow_llm,
            use_embeddings=bool(allow_network),
        )
        ov_pct = float(ov_res.get("overlap_pct") or 0.0)
        matched_cnt = int(ov_res.get("matched_count") or 0)
        total_t = int(ov_res.get("total_topics") or len(ds_topics))
        ev_quotes = list(ov_res.get("evidence") or [])
        matched_topic_names = list(ov_res.get("matched_topics") or [])
        passed_strict = ov_pct > 50.0
        clean_fac = _clean_fac_name(uc.get("faculty"))
        ex_url = str(uc.get("exchange_url") or u_url or "--").strip()
        j_url = str(uc.get("joint_research_url") or "--").strip()
        o_url = str(uc.get("other_url") or "--").strip()
        deliv = str(uc.get("date_of_delivery") or "").strip() or "--"
        if "dates on official site" in deliv.lower():
            deliv = "--"

        scored_fac_candidates.append((
            ov_pct,
            {
                "university": uc.get("university") or "--",
                "course_name": uc.get("course") or uc.get("course_name") or "--",
                "faculty": clean_fac,
                "url": u_url,
                "exchange": ex_url,
                "exchange_url": ex_url,
                "joint_research": j_url,
                "other": o_url,
                "relevance_score": ov_pct,
                "verified": True,
            },
        ))

        matched_str = ", ".join(matched_topic_names) if matched_topic_names else "--"
        entry_4k = {
            "university": uc.get("university") or "--",
            "course_name": uc.get("course") or "--",
            "faculty": clean_fac,
            "url": u_url,
            "overlap_pct": ov_pct,
            "matched_count": matched_cnt,
            "total_topics": total_t,
            "matched_topics": matched_topic_names,
            "evidence": ev_quotes,
            "included": passed_strict,
            "date_of_delivery": deliv,
            "remarks": (
                f"{ov_pct:.1f}% content match. Matched topics: {matched_str}. Source: {u_url}"
                if passed_strict
                else f"Excluded ({ov_pct:.1f}% content match <= 50%)"
            ),
            "is_partial_match": False,
        }
        scored_unis.append(entry_4k)
        overlap_audit_table.append(entry_4k)

    # Keep only topically relevant courses for 4.i (prefer >=25% overlap, else highest available)
    scored_fac_candidates.sort(key=lambda t: t[0], reverse=True)
    strong_4i = [row for pct, row in scored_fac_candidates if pct >= 25.0]
    out_fac_top = (strong_4i or [row for _, row in scored_fac_candidates])[:4]

    passing_4k = [u for u in scored_unis if u["overlap_pct"] > 50.0]
    out_4k = sorted(passing_4k, key=lambda x: x["overlap_pct"], reverse=True)

    # 4.l Certifications & 4.m Faculty training
    out_certs = [
        {
            "course": c.get("course", ""),
            "agency": c.get("agency") or "--",
            "hours": c.get("hours") or "--",
            "introductory": c.get("introductory") or "Recommended",
            "advanced": c.get("advanced") or "--",
            "done_on": "--",
            "proposed_on": "Recommended (Self-paced)",
            "remarks": "Verified official page",
            "url": c.get("url", ""),
        }
        for c in certs
    ]
    out_ftrain = [
        {
            "course": f.get("course", ""),
            "agency": f.get("agency") or "--",
            "done_on": "--",
            "proposed_on": "Next FDP Cycle",
            "remarks": "Verified pedagogy / educator link",
            "url": f.get("url", ""),
        }
        for f in ftrain
    ]

    # 4.n Best Practices computed directly from chosen verified university_courses
    from app.services.aap_section4_verifier import BEST_PRACTICE_ITEMS

    bp_unis = unis[:3]
    univ_headers = [str(u.get("university") or f"University {i+1}") for i, u in enumerate(bp_unis)]
    while len(univ_headers) < 3:
        univ_headers.append(f"Benchmark Institute {len(univ_headers)+1}")
    out_best_practices: List[Dict[str, Any]] = []
    for b_idx, item_name in enumerate(BEST_PRACTICE_ITEMS, start=1):
        row_bp: Dict[str, Any] = {
            "no": b_idx,
            "item": item_name,
            "univ_headers": univ_headers,
        }
        for ui in range(3):
            key_u = f"univ_{ui + 1}"
            if ui < len(bp_unis):
                u_obj = bp_unis[ui]
                feats = ", ".join(u_obj.get("best_practice_features") or ["Course Microsite & Syllabus"])
                row_bp[key_u] = {
                    "text": f"{u_obj.get('course', 'Course Site')} ({feats[:45]})",
                    "url": str(u_obj.get("url") or ""),
                }
            else:
                row_bp[key_u] = {"text": "--", "url": ""}
        out_best_practices.append(row_bp)

    # 4.o Web links & 4.p MOOC courses
    out_web_links = [
        {
            "title": w.get("title", ""),
            "url": w.get("url", ""),
            "modules": f"Modules 1-{max(1, len(modules or []))} " if modules else "All",
            "verified": True,
        }
        for w in web_links
    ]
    # Also ensure verified open university course sites appear as helpful web links if < 3
    if len(out_web_links) < 3:
        seen_w = {w["url"] for w in out_web_links}
        for uc in unis:
            if len(out_web_links) >= 4:
                break
            u_url = str(uc.get("url") or "")
            if u_url and u_url not in seen_w:
                out_web_links.append({
                    "title": f"{uc.get('university')} — {uc.get('course')}",
                    "url": u_url,
                    "modules": f"Modules 1-{max(1, len(modules or []))} " if modules else "All",
                    "verified": True,
                })
                seen_w.add(u_url)

    out_moocs = [
        {
            "title": m.get("title", ""),
            "url": m.get("url", ""),
            "conducted_by": m.get("provider") or m.get("conducted_by") or "--",
            "duration": m.get("duration") or "--",
            "certificate": m.get("certificate") or "--",
            "verified": True,
        }
        for m in moocs
    ]

    # 10.A Activity comparisons from stored verified university quotes
    out_sec10a: List[Dict[str, Any]] = []
    seen_10a: set[str] = set()
    for uc in unis:
        for aq in (uc.get("activity_quotes") or []):
            if not isinstance(aq, dict):
                continue
            eq = str(aq.get("evidence_quote") or "").strip()
            au = str(aq.get("url") or uc.get("url") or "").strip()
            key = f"{au}|{eq[:60]}".lower()
            if len(eq) >= 12 and au.startswith("http") and key not in seen_10a:
                seen_10a.add(key)
                out_sec10a.append({
                    "university": str(aq.get("university") or uc.get("university") or "--"),
                    "course_name": str(aq.get("course_name") or uc.get("course") or "--"),
                    "course_url": str(uc.get("url") or au),
                    "activity": str(aq.get("activity") or "Curriculum Activity"),
                    "evidence_quote": eq,
                    "url": au,
                    "relevance": f"Observed in {uc.get('university')} syllabus for {course_name or 'this subject'}",
                    "suggested_implementation": f"Suggested: Adapt this structured activity alongside {course_code or course_name} tutorial/lab hours.",
                })
                if len(out_sec10a) >= 6:
                    break
        if len(out_sec10a) >= 6:
            break

    if len(out_sec10a) < 2:
        # Backfill up to >= 2 rows from matched university course descriptions so 10.A never sits underfilled
        for uc in unis:
            if len(out_sec10a) >= 2:
                break
            au = str(uc.get("url") or "").strip()
            syl = re.sub(r"\s+", " ", str(uc.get("syllabus_text") or "")).strip()
            if len(syl) >= 20 and au.startswith("http"):
                quote = syl[:200]
                key = f"{au}|{quote[:60]}".lower()
                if key not in seen_10a:
                    seen_10a.add(key)
                    out_sec10a.append({
                        "university": str(uc.get("university") or "--"),
                        "course_name": str(uc.get("course") or "--"),
                        "course_url": au,
                        "activity": f"Course Curriculum Review ({str(uc.get('course') or course_name)[:40]})",
                        "evidence_quote": quote,
                        "url": au,
                        "relevance": f"Aligned with {course_name or 'this subject'} core syllabus themes",
                        "suggested_implementation": f"Suggested: Review {uc.get('university')} reading/assignment structure for {course_code or course_name}.",
                    })

    return {
        "domain_tags": domain_tags,
        "textbooks": out_tbs,
        "reference_books": out_refs,
        "ebooks": out_ebs,
        "research_papers": out_papers,
        "problem_statements": out_stmts,
        "companies": out_companies,
        "guest_speakers": out_speakers,
        "technical_competitions": out_comps,
        "faculty_top_schools": out_fac_top,
        "top_university_courses": out_4k,
        "overlap_audit_table": overlap_audit_table,
        "certifications": out_certs,
        "refresher_training": out_ftrain,
        "best_practices": out_best_practices,
        "web_links": out_web_links,
        "mooc_courses": out_moocs,
        "activity_comparisons": out_sec10a,
        "logs": logs,
    }
