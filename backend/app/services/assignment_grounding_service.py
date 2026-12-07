"""
Canonical Course Grounding & Syllabus Dimension Builder (Assignment Generator Phase 2).

Purely deterministic extraction from Course, DetailedSyllabus, AAPSection, and
confirmed Programme Structure facts:
- Zero LLM calls
- Zero hardcoded course codes, topics, COs, or marks
- Builds `"syllabus"` dimensions (Topic Anchor + Topic Cross-Link Pairs) strictly in code
- Extracts ONLY already-verified textbooks/reference books/online links (no fabricated URLs)
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.api.routes.structure import load_saved_structure_facts_for_course
from app.models.aap_section import AAPSection
from app.models.course import Course
from app.models.detailed_syllabus import DetailedSyllabus
from app.models.document_chunk import DocumentChunk
from app.models.question_paper import ReferenceMaterial

_NOISE_PATTERNS = (
    "faculty to enter",
    "to be added",
    "tbd",
    "n/a",
    "placeholder",
)


@dataclass
class CourseGroundingPayload:
    course_id: str
    course_code: str
    course_name: str
    semester: str
    program: Optional[str]
    department: Optional[str]
    academic_year: Optional[str]
    credits: Optional[float]
    teaching_hours: Optional[int]

    has_approved_detailed_syllabus: bool
    has_draft_detailed_syllabus: bool
    has_confirmed_structure: bool
    isa_marks: Optional[int]

    modules_all: List[Dict[str, Any]] = field(default_factory=list)
    modules_in_scope: List[Dict[str, Any]] = field(default_factory=list)
    topics_in_scope: List[str] = field(default_factory=list)
    course_outcomes: List[Dict[str, str]] = field(default_factory=list)
    learning_outcomes: List[Dict[str, str]] = field(default_factory=list)
    verified_resources: List[Dict[str, str]] = field(default_factory=list)
    missing_notes: List[str] = field(default_factory=list)


def _is_noise_text(text: str) -> bool:
    low = text.strip().lower()
    if not low:
        return True
    return any(p in low for p in _NOISE_PATTERNS)


def _split_subtopics(raw: Any) -> List[str]:
    if isinstance(raw, list):
        parts: List[str] = []
        for item in raw:
            parts.extend(_split_subtopics(item))
        return parts
    if not isinstance(raw, str):
        return []
    # Split on semicolons, newlines, or top-level commas while preserving parenthesized phrases
    tokens = re.split(r"[;\n]+|,\s+(?![^()]*\))", raw)
    out: List[str] = []
    for tok in tokens:
        cleaned = re.sub(r"^\d+[\.\)]\s*", "", tok.strip()).strip(" .:-")
        cleaned = re.sub(r"^(?:and|or)\s+", "", cleaned, flags=re.I).strip(" .:-")
        if len(cleaned) >= 2 and not _is_noise_text(cleaned):
            out.append(cleaned)
    return out


def _normalize_modules(raw_modules: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw_modules, list):
        return []
    out: List[Dict[str, Any]] = []
    for idx, mod in enumerate(raw_modules, start=1):
        if isinstance(mod, dict):
            title = str(mod.get("title") or mod.get("module_name") or mod.get("name") or f"Module {idx}").strip()
            num_raw = mod.get("module_no") or mod.get("module_number") or mod.get("number") or idx
            try:
                num = int(num_raw)
            except Exception:
                num = idx
            hrs_raw = mod.get("hours") or mod.get("contact_hours")
            try:
                hrs = float(hrs_raw) if hrs_raw is not None else None
            except Exception:
                hrs = None
            raw_topics = mod.get("topics") or mod.get("content") or mod.get("subtopics") or ""
            subtopics = _split_subtopics(raw_topics)
            if not _is_noise_text(title):
                out.append(
                    {
                        "module_number": num,
                        "title": title,
                        "hours": hrs,
                        "subtopics": subtopics,
                        "raw_topics": raw_topics if isinstance(raw_topics, str) else "; ".join(subtopics),
                    }
                )
        elif isinstance(mod, str) and not _is_noise_text(mod):
            out.append(
                {
                    "module_number": idx,
                    "title": mod.strip(),
                    "hours": None,
                    "subtopics": [],
                    "raw_topics": mod.strip(),
                }
            )
    return out


def filter_modules_by_scope(modules: List[Dict[str, Any]], module_scope: Optional[str]) -> List[Dict[str, Any]]:
    if not modules or not module_scope:
        return list(modules)
    scope = module_scope.strip()
    if not scope or "full" in scope.lower() or "all" in scope.lower():
        return list(modules)

    # Check numeric ranges like "Modules 1-3" or explicit mentions "Module 5" / "Module 2, 4"
    selected_nums: set[int] = set()
    for a, b in re.findall(r"(\d+)\s*[-–to]+\s*(\d+)", scope, flags=re.I):
        lo, hi = int(a), int(b)
        if 1 <= lo <= hi <= 20:
            selected_nums.update(range(lo, hi + 1))

    # Individual integers after removing ranges
    stripped = re.sub(r"\d+\s*[-–to]+\s*\d+", " ", scope, flags=re.I)
    for num_str in re.findall(r"\b(\d+)\b", stripped):
        n = int(num_str)
        if 1 <= n <= 20:
            selected_nums.add(n)

    if selected_nums:
        matched = [m for m in modules if m.get("module_number") in selected_nums]
        if matched:
            return matched

    # Title substring fallback
    low_scope = scope.lower()
    matched_titles = [m for m in modules if m.get("title", "").lower() in low_scope]
    return matched_titles or list(modules)


def _normalize_course_outcomes(raw_cos: Any) -> List[Dict[str, str]]:
    if not isinstance(raw_cos, list):
        return []
    out: List[Dict[str, str]] = []
    seen_codes: set[str] = set()
    for idx, co in enumerate(raw_cos, start=1):
        code = f"CO{idx}"
        statement = ""
        bloom = ""
        if isinstance(co, dict):
            code = str(co.get("code") or co.get("co_id") or co.get("co_code") or f"CO{idx}").strip().upper()
            statement = str(co.get("statement") or co.get("description") or co.get("text") or "").strip()
            bloom = str(co.get("blooms_level") or co.get("bloom_level") or "").strip()
        elif isinstance(co, str):
            text = co.strip()
            m = re.match(r"^(CO\d+)\s*[:.\-–]?\s*(.+)$", text, flags=re.I)
            if m:
                code = m.group(1).upper()
                statement = m.group(2).strip()
            else:
                statement = text
        if not statement or _is_noise_text(statement):
            continue
        if code in seen_codes:
            continue
        seen_codes.add(code)
        out.append({"code": code, "statement": statement, "blooms_level": bloom})
    return out


def _normalize_learning_outcomes(raw_los: Any) -> List[Dict[str, str]]:
    if not isinstance(raw_los, list):
        return []
    out: List[Dict[str, str]] = []
    for idx, lo in enumerate(raw_los, start=1):
        if isinstance(lo, dict):
            code = str(lo.get("code") or lo.get("lo_id") or f"LO{idx}").strip()
            stmt = str(lo.get("statement") or lo.get("description") or lo.get("text") or "").strip()
        elif isinstance(lo, str):
            code = f"LO{idx}"
            stmt = lo.strip()
        else:
            continue
        if stmt and not _is_noise_text(stmt):
            out.append({"code": code, "statement": stmt})
    return out


def _collect_verified_resources(sources: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Collect ONLY already-verified books/links from Course & DetailedSyllabus DB payloads."""
    out: List[Dict[str, str]] = []
    seen_keys: set[str] = set()

    def _add(title: str, url: Optional[str], kind: str, authors: str = "") -> None:
        t_clean = title.strip()
        if not t_clean or _is_noise_text(t_clean):
            return
        u_clean = (url or "").strip()
        if u_clean and not re.match(r"^https?://", u_clean, flags=re.I):
            u_clean = ""
        key = (u_clean or t_clean).lower()
        if key in seen_keys:
            return
        seen_keys.add(key)
        entry: Dict[str, str] = {"id": f"ref_{len(out) + 1}", "kind": kind, "title": t_clean}
        if authors:
            entry["authors"] = authors.strip()
        if u_clean:
            entry["url"] = u_clean
        out.append(entry)

    for src in sources:
        if not isinstance(src, dict):
            continue
        for key, kind in (("textbooks", "textbook"), ("reference_books", "reference_book"), ("ebooks", "ebook")):
            items = src.get(key)
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict):
                        if item.get("verified") is False or item.get("status") == "unverified":
                            continue
                        title = str(item.get("title") or item.get("citation") or "").strip()
                        url = str(item.get("url") or item.get("link") or "").strip()
                        authors = str(item.get("authors") or item.get("author") or "")
                        _add(title, url, kind, authors)
                    elif isinstance(item, str):
                        _add(item, None, kind)
        for key in ("online_references", "web_links"):
            items = src.get(key)
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict):
                        if item.get("verified") is False:
                            continue
                        url = str(item.get("url") or item.get("link") or "").strip()
                        title = str(item.get("title") or item.get("name") or url).strip()
                        if url:
                            _add(title, url, "online_reference")
                    elif isinstance(item, str) and item.strip().startswith("http"):
                        _add(item.strip(), item.strip(), "online_reference")
    return out


def _extract_isa_marks(facts: Optional[Dict[str, Any]]) -> Optional[int]:
    if not isinstance(facts, dict):
        return None
    assessment = facts.get("assessment")
    if isinstance(assessment, dict):
        for key in ("isa", "isa_marks", "ia", "internal_assessment", "term_work"):
            val = assessment.get(key)
            if isinstance(val, (int, float)) and val > 0:
                return int(val)
        theory = assessment.get("theory")
        if isinstance(theory, dict):
            val = theory.get("isa") or theory.get("isa_marks")
            if isinstance(val, (int, float)) and val > 0:
                return int(val)
    c_facts = facts.get("course")
    if isinstance(c_facts, dict):
        for key in ("isa", "isa_marks"):
            val = c_facts.get(key)
            if isinstance(val, (int, float)) and val > 0:
                return int(val)
    return None


def extract_course_grounding(
    db: Session,
    course: Course,
    *,
    module_scope: Optional[str] = None,
) -> CourseGroundingPayload:
    """Gather all verified course syllabus/structure facts without LLM calls."""
    snap = course.context_snapshot if isinstance(course.context_snapshot, dict) else {}

    approved_ds = (
        db.query(DetailedSyllabus)
        .filter(DetailedSyllabus.course_id == course.id, DetailedSyllabus.status == "Approved")
        .order_by(DetailedSyllabus.version.desc())
        .first()
    )
    draft_ds = (
        db.query(DetailedSyllabus)
        .filter(DetailedSyllabus.course_id == course.id, DetailedSyllabus.status != "Approved")
        .order_by(DetailedSyllabus.version.desc())
        .first()
    )
    active_ds = approved_ds or draft_ds
    ds_content: Dict[str, Any] = active_ds.content if (active_ds and isinstance(active_ds.content, dict)) else {}
    snap_ds = snap.get("approved_detailed_syllabus") if isinstance(snap.get("approved_detailed_syllabus"), dict) else {}

    aap_rows = (
        db.query(AAPSection)
        .filter(
            AAPSection.course_id == course.id,
            AAPSection.section_key.in_(["course_outcomes", "syllabus_analysis", "course_info"]),
        )
        .all()
    )
    aap_map = {r.section_key: r.content for r in aap_rows}

    raw_modules = (
        ds_content.get("modules")
        or snap_ds.get("modules")
        or snap.get("canonical_modules")
        or snap.get("modules")
        or (aap_map["syllabus_analysis"].get("modules") if isinstance(aap_map.get("syllabus_analysis"), dict) else None)
        or (snap.get("parsed_syllabus", {}).get("modules") if isinstance(snap.get("parsed_syllabus"), dict) else None)
        or []
    )
    modules_all = _normalize_modules(raw_modules)
    modules_in_scope = filter_modules_by_scope(modules_all, module_scope)

    topics_in_scope: List[str] = []
    seen_topics: set[str] = set()
    for m in modules_in_scope:
        t = str(m.get("title") or "").strip()
        if t and t.lower() not in seen_topics:
            seen_topics.add(t.lower())
            topics_in_scope.append(t)

    raw_cos = (
        ds_content.get("course_outcomes")
        or snap_ds.get("course_outcomes")
        or (aap_map.get("course_outcomes") if isinstance(aap_map.get("course_outcomes"), list) else None)
        or snap.get("course_outcomes")
        or []
    )
    cos = _normalize_course_outcomes(raw_cos)

    raw_los = (
        ds_content.get("learning_outcomes")
        or snap_ds.get("learning_outcomes")
        or snap.get("learning_outcomes")
        or []
    )
    los = _normalize_learning_outcomes(raw_los)

    verified_resources = _collect_verified_resources([ds_content, snap_ds, snap])

    confirmed_facts = load_saved_structure_facts_for_course(db, course)
    has_confirmed = bool(confirmed_facts and confirmed_facts.get("confirmed"))
    isa_marks = _extract_isa_marks(confirmed_facts) if has_confirmed else None

    missing_notes: List[str] = []
    if not modules_all:
        missing_notes.append("No syllabus modules found yet. Generate or import a Detailed Syllabus first for deeper topic grounding.")
    if not cos:
        missing_notes.append("Course Outcomes (COs) are not yet defined for this course.")
    if not los and not active_ds and not snap_ds:
        missing_notes.append("Learning Outcomes (LOs) and verified references require a Detailed Syllabus draft or approval.")
    if not has_confirmed or isa_marks is None:
        missing_notes.append(
            "Confirmed Programme Structure ISA marks were not found; total marks use a suggested default unless edited."
        )

    return CourseGroundingPayload(
        course_id=str(course.id),
        course_code=(course.course_code or "").strip(),
        course_name=(course.course_name or "").strip(),
        semester=course.semester or "",
        program=course.program,
        department=course.department,
        academic_year=course.academic_year,
        credits=course.credits,
        teaching_hours=course.teaching_hours,
        has_approved_detailed_syllabus=(approved_ds is not None or bool(snap_ds)),
        has_draft_detailed_syllabus=(draft_ds is not None),
        has_confirmed_structure=has_confirmed,
        isa_marks=isa_marks,
        modules_all=modules_all,
        modules_in_scope=modules_in_scope,
        topics_in_scope=topics_in_scope,
        course_outcomes=cos,
        learning_outcomes=los,
        verified_resources=verified_resources,
        missing_notes=missing_notes,
    )


def build_syllabus_dimensions(grounding: CourseGroundingPayload) -> List[Dict[str, Any]]:
    """
    Build deterministic `"syllabus"` dimensions strictly in code from the real syllabus
    modules/subtopics in scope (NEVER delegated to the LLM).
    """
    anchor_candidates: List[str] = []
    seen: set[str] = set()

    # Primary anchors: module titles or clean subtopics when scope is narrow (e.g., 1 module)
    if len(grounding.modules_in_scope) >= 3:
        for mod in grounding.modules_in_scope:
            title = str(mod.get("title") or "").strip()
            if title and not _is_noise_text(title) and title.lower() not in seen:
                seen.add(title.lower())
                anchor_candidates.append(title)
    else:
        for mod in grounding.modules_in_scope:
            subtopics = list(mod.get("subtopics") or [])
            if len(subtopics) >= 2:
                for st in subtopics:
                    if st.lower() not in seen:
                        seen.add(st.lower())
                        anchor_candidates.append(st)
            else:
                title = str(mod.get("title") or "").strip()
                if title and title.lower() not in seen:
                    seen.add(title.lower())
                    anchor_candidates.append(title)

    # Secondary enrichment from subtopics if module titles were fewer than 3
    if len(anchor_candidates) < 3:
        for mod in grounding.modules_in_scope:
            for st in mod.get("subtopics") or []:
                if st.lower() not in seen:
                    seen.add(st.lower())
                    anchor_candidates.append(st)
                if len(anchor_candidates) >= 6:
                    break
            if len(anchor_candidates) >= 6:
                break

    if not anchor_candidates:
        raise ValueError(
            "Cannot build syllabus dimensions: course has no syllabus modules or topics in scope."
        )

    anchor_values = [
        {"value": topic, "verbatim_phrase": topic, "difficulty": "medium", "tier": 2.0}
        for topic in anchor_candidates
    ]
    dims: List[Dict[str, Any]] = [
        {
            "name": "Anchor Topic",
            "kind": "syllabus",
            "values": anchor_values,
        }
    ]

    if len(anchor_candidates) >= 2:
        pair_anchors = anchor_candidates[:6]
        pairs = [
            f"{a} \u2194 {b}"
            for a, b in itertools.combinations(pair_anchors, 2)
        ]
        dims.append(
            {
                "name": "Topic Cross-Link Pair",
                "kind": "syllabus",
                "values": [
                    {"value": p, "verbatim_phrase": p, "difficulty": "medium", "tier": 2.0}
                    for p in pairs
                ],
            }
        )

    return dims


def extract_reference_passages_for_course(
    db: Session,
    course_id: Any,
) -> List[Dict[str, str]]:
    """
    Collect short text passages from extracted course reference materials (`ReferenceMaterial`)
    or course `DocumentChunk` records, preserving stable `source_id`s for provenance.
    Returns [] when no extracted reference materials exist for the course.
    """
    passages: List[Dict[str, str]] = []
    seen_snippets: set[str] = set()

    materials = (
        db.query(ReferenceMaterial)
        .filter(ReferenceMaterial.course_id == course_id)
        .order_by(ReferenceMaterial.created_at.desc())
        .all()
    )
    for mat in materials:
        if mat.chunks and isinstance(mat.chunks, list):
            for idx, ch in enumerate(mat.chunks):
                if not isinstance(ch, dict):
                    continue
                txt = re.sub(r"\s+", " ", str(ch.get("text") or ch.get("content") or "")).strip()
                if len(txt) < 30 or _is_noise_text(txt):
                    continue
                snippet = txt[:280].strip()
                sig = snippet[:120].lower()
                if sig in seen_snippets:
                    continue
                seen_snippets.add(sig)
                passages.append(
                    {
                        "source_id": f"refmat:{mat.id}:c{idx}",
                        "title": mat.filename,
                        "text": snippet,
                    }
                )
        elif mat.extracted_text and isinstance(mat.extracted_text, str):
            txt = re.sub(r"\s+", " ", mat.extracted_text).strip()
            if len(txt) >= 30 and not _is_noise_text(txt):
                snippet = txt[:280].strip()
                sig = snippet[:120].lower()
                if sig not in seen_snippets:
                    seen_snippets.add(sig)
                    passages.append(
                        {
                            "source_id": f"refmat:{mat.id}:full",
                            "title": mat.filename,
                            "text": snippet,
                        }
                    )

    if not passages:
        doc_chunks = (
            db.query(DocumentChunk)
            .filter(DocumentChunk.course_id == course_id)
            .order_by(DocumentChunk.chunk_index.asc())
            .limit(40)
            .all()
        )
        for ch in doc_chunks:
            txt = re.sub(r"\s+", " ", str(ch.content or "")).strip()
            if len(txt) < 30 or _is_noise_text(txt):
                continue
            snippet = txt[:280].strip()
            sig = snippet[:120].lower()
            if sig in seen_snippets:
                continue
            seen_snippets.add(sig)
            passages.append(
                {
                    "source_id": f"chunk:{ch.id}",
                    "title": ch.source_path or ch.source_type,
                    "text": snippet,
                }
            )

    return passages


def select_relevant_passages(
    passages: List[Dict[str, str]],
    *,
    anchor_topic: str,
    pair_topic: str = "",
    limit: int = 2,
) -> List[Dict[str, str]]:
    """Rank extracted course reference passages against a student's anchor/pair topics."""
    if not passages or limit <= 0:
        return []
    query_blob = f"{anchor_topic} {pair_topic}".lower()
    keywords = [w for w in re.findall(r"[a-z0-9]{3,}", query_blob) if w not in {"and", "the", "for", "with"}]
    scored: List[Tuple[int, int, Dict[str, str]]] = []
    for idx, p in enumerate(passages):
        text_low = f"{p.get('title', '')} {p.get('text', '')}".lower()
        hits = sum(1 for kw in set(keywords) if kw in text_low)
        scored.append((hits, -idx, p))
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    relevant = [p for hits, _, p in scored if hits > 0][:limit]
    if not relevant and passages:
        relevant = passages[: min(limit, len(passages))]
    return relevant
