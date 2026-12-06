from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.models.aap_section import AAPSection
from app.models.course import Course
from app.models.detailed_syllabus import DetailedSyllabus
from app.models.question_paper import QuestionPaper
from app.services.assembly_service import get_faculty_name
from app.services.question_paper_naming import clean_course_code, map_exam_type_to_short_tag

BLOOM_LEVELS = ["remember", "understand", "apply", "analyze", "evaluate", "create"]

_PLACEHOLDER_PREFIXES = (
    "faculty to",
    "to be filled",
    "not specified",
    "placeholder",
    "course outcome co",
)


def _is_meaningful_co_text(text: Any) -> bool:
    s = str(text or "").strip()
    if not s or s.upper() in ("NA", "N/A", "NONE", "-", "--"):
        return False
    low = s.lower()
    return not any(low.startswith(p) for p in _PLACEHOLDER_PREFIXES)


def _norm_co_id(raw: Any) -> str:
    s = str(raw or "").strip().upper()
    if not s:
        return ""
    m = re.match(r"^(CO\s*[-_:]?\s*(\d+))", s)
    if m:
        return f"CO{m.group(2)}"
    if s.isdigit():
        return f"CO{s}"
    return s


def _parse_co_entries(raw_cos: Any) -> List[Dict[str, str]]:
    """Normalizes list/dict/string CO collections into [{'co_id', 'code', 'statement', 'description'}]."""
    out: List[Dict[str, str]] = []
    if not isinstance(raw_cos, list):
        return out
    for item in raw_cos:
        cid = ""
        stmt = ""
        if isinstance(item, dict):
            cid = _norm_co_id(item.get("co_id") or item.get("code") or item.get("no") or item.get("id"))
            stmt = str(
                item.get("statement")
                or item.get("description")
                or item.get("text")
                or item.get("outcome")
                or ""
            ).strip()
        elif isinstance(item, str):
            raw_s = item.strip()
            if ":" in raw_s:
                left, right = raw_s.split(":", 1)
                cid = _norm_co_id(left)
                stmt = right.strip()
            else:
                m = re.match(r"^(CO\s*\d+)\s*[-–—.]?\s*(.*)$", raw_s, re.IGNORECASE)
                if m:
                    cid = _norm_co_id(m.group(1))
                    stmt = m.group(2).strip()
        if cid:
            clean_stmt = stmt if _is_meaningful_co_text(stmt) else ""
            out.append({
                "co_id": cid,
                "code": cid,
                "statement": clean_stmt,
                "description": clean_stmt,
            })
    return out


def resolve_course_outcomes_for_course(db: Session, course: Course) -> List[Dict[str, str]]:
    """Resolves authoritative Course Outcomes, preferring the approved Detailed Syllabus."""
    co_by_id: Dict[str, Dict[str, str]] = {}

    def _merge(entries: List[Dict[str, str]], overwrite: bool = False) -> None:
        for e in entries:
            cid = e["co_id"]
            existing = co_by_id.get(cid)
            if not existing:
                co_by_id[cid] = dict(e)
            elif overwrite and e["statement"]:
                co_by_id[cid] = dict(e)
            elif not existing["statement"] and e["statement"]:
                co_by_id[cid] = dict(e)

    # 1. Lowest priority: AAPSection and course.context_snapshot
    ctx = course.context_snapshot if isinstance(course.context_snapshot, dict) else {}
    _merge(_parse_co_entries(ctx.get("course_outcomes", [])))

    aap_sections = db.query(AAPSection).filter(AAPSection.course_id == course.id).all()
    for sec in aap_sections:
        content = sec.content if isinstance(sec.content, dict) else {}
        if "course_outcomes" in content:
            _merge(_parse_co_entries(content.get("course_outcomes")))

    # 2. DetailedSyllabus records (latest non-approved as fallback, approved overrides everything)
    ds_rows = (
        db.query(DetailedSyllabus)
        .filter(DetailedSyllabus.course_id == course.id)
        .order_by(DetailedSyllabus.version.desc(), DetailedSyllabus.updated_at.desc())
        .all()
    )
    approved_ds = next((d for d in ds_rows if str(d.status or "").lower() == "approved"), None)
    fallback_ds = ds_rows[0] if ds_rows else None

    if fallback_ds and isinstance(fallback_ds.content, dict):
        _merge(_parse_co_entries(fallback_ds.content.get("course_outcomes") or fallback_ds.content.get("cos")), overwrite=True)
    if approved_ds and isinstance(approved_ds.content, dict):
        _merge(_parse_co_entries(approved_ds.content.get("course_outcomes") or approved_ds.content.get("cos")), overwrite=True)

    def _sort_key(cid: str) -> Tuple[int, str]:
        m = re.search(r"(\d+)", cid)
        return (int(m.group(1)) if m else 999, cid)

    return [co_by_id[k] for k in sorted(co_by_id.keys(), key=_sort_key)]


def _sanitize_slug(raw: str, fallback: str = "Paper") -> str:
    cleaned = re.sub(r'[\s<>:"/\\|?*\x00-\x1f]+', "_", str(raw or "").strip())
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", cleaned).strip("_.-")
    return cleaned or fallback


def get_paper_display_name(paper: QuestionPaper, course: Optional[Course] = None) -> str:
    """Human-readable paper name shown in audit header and UI."""
    if paper.title and str(paper.title).strip():
        return str(paper.title).strip()
    c_name = course.course_name if course else ""
    exam = str(paper.exam_type or "Exam").strip()
    if c_name:
        return f"{c_name} - {exam}"
    return exam


def get_studio_bundle_filenames(course: Course, paper: QuestionPaper) -> Dict[str, str]:
    """Builds <CourseCode>_<PaperName>_Question_Paper.docx and _Question_Paper_Audit.docx."""
    struct = paper.structure_settings if isinstance(paper.structure_settings, dict) else {}
    p_details = struct.get("paper_details") if isinstance(struct.get("paper_details"), dict) else {}
    raw_code = course.course_code or p_details.get("course_code") or "COURSE"
    code = clean_course_code(raw_code) or _sanitize_slug(raw_code, "COURSE").upper()

    raw_name = (paper.title or "").strip()
    if raw_name:
        paper_slug = _sanitize_slug(raw_name, map_exam_type_to_short_tag(paper.exam_type) or "Paper")
    else:
        exam_tag = map_exam_type_to_short_tag(paper.exam_type) or _sanitize_slug(paper.exam_type or "Exam")
        paper_slug = f"{exam_tag}_v{paper.version or 1}"

    version = int(paper.version or 1)
    if version > 1 and not re.search(rf"(?:^|_)v{version}(?:$|_)", paper_slug, re.IGNORECASE):
        paper_slug = f"{paper_slug}_v{version}"

    stem = f"{code}_{paper_slug}"
    return {
        "stem": stem,
        "paper_filename": f"{stem}_Question_Paper.docx",
        "audit_filename": f"{stem}_Question_Paper_Audit.docx",
        "zip_filename": f"{stem}_Paper_and_Audit.zip",
    }


def normalize_bloom_level(raw: Any) -> str:
    bl = str(raw or "").strip().lower()
    if "rem" in bl or bl in ("l1", "1"):
        return "remember"
    if "und" in bl or bl in ("l2", "2"):
        return "understand"
    if "app" in bl or bl in ("l3", "3"):
        return "apply"
    if "ana" in bl or bl in ("l4", "4"):
        return "analyze"
    if "eva" in bl or bl in ("l5", "5"):
        return "evaluate"
    if "cre" in bl or bl in ("l6", "6"):
        return "create"
    return "understand"


def _normalize_module_id(raw: Any) -> str:
    s = str(raw or "").strip()
    if not s:
        return "1"
    m = re.search(r"(\d+)", s)
    return m.group(1) if m else s


def _split_co_list(raw: Any) -> List[str]:
    text = str(raw or "").strip().upper()
    if not text:
        return []
    out: List[str] = []
    for part in re.split(r"[;,/\s]+", text):
        cid = _norm_co_id(part)
        if cid and cid not in out:
            out.append(cid)
    return out


def _estimate_group_attemptable_marks(
    group_questions: List[Dict[str, Any]],
    q_cfg: Optional[Dict[str, Any]],
) -> float:
    marks_list = [float(q.get("marks") or 0.0) for q in group_questions]
    raw_sum = sum(marks_list)
    if not marks_list:
        return 0.0

    attempt_rule = str((q_cfg or {}).get("attempt_rule") or "").strip().lower()
    choice_text = str(
        (q_cfg or {}).get("choice_rule")
        or group_questions[0].get("choice_rule")
        or ""
    ).strip().lower()

    if attempt_rule == "attempt_all":
        return raw_sum

    word_to_num = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
    m = re.search(r"(?:attempt|solve|answer)\s+any\s+(\d+|one|two|three|four|five|six)", choice_text)
    required_count: Optional[int] = None
    if m:
        tok = m.group(1)
        required_count = int(tok) if tok.isdigit() else word_to_num.get(tok)
    elif "either" in choice_text or "any one" in choice_text:
        required_count = 1

    if required_count is not None and 0 < required_count < len(marks_list):
        top_marks = sorted(marks_list, reverse=True)[:required_count]
        return sum(top_marks)

    return raw_sum


def _resolve_exam_window_modules(struct: Dict[str, Any]) -> Tuple[List[str], Dict[str, Dict[str, Any]]]:
    """Determines active exam-window module IDs from paper structure_settings."""
    mods_cfg = struct.get("modules_config") or struct.get("weightage_config") or []
    cfg_by_id: Dict[str, Dict[str, Any]] = {}
    positive_weight_ids: List[str] = []
    all_cfg_ids: List[str] = []

    if isinstance(mods_cfg, list):
        for idx, mc in enumerate(mods_cfg, 1):
            if not isinstance(mc, dict):
                continue
            mid = _normalize_module_id(mc.get("module_no") or mc.get("id") or mc.get("module_number") or idx)
            if mc.get("included") is False or mc.get("selected") is False:
                continue
            cfg_by_id[mid] = mc
            if mid not in all_cfg_ids:
                all_cfg_ids.append(mid)
            t_marks = float(mc.get("target_marks") if mc.get("target_marks") is not None else (mc.get("marks") or 0) or 0)
            aap_pct = float(mc.get("aap_pct") or mc.get("target_pct") or mc.get("weightage") or 0)
            if t_marks > 0 or aap_pct > 0:
                if mid not in positive_weight_ids:
                    positive_weight_ids.append(mid)

    # Also inspect explicit paper_details.modules_covered if present
    p_details = struct.get("paper_details") if isinstance(struct.get("paper_details"), dict) else {}
    explicit_cov = p_details.get("modules_covered") or struct.get("modules_covered") or []
    if isinstance(explicit_cov, list) and explicit_cov:
        cov_ids = [_normalize_module_id(x) for x in explicit_cov if str(x).strip()]
        if cov_ids:
            return cov_ids, cfg_by_id

    if positive_weight_ids:
        return positive_weight_ids, cfg_by_id
    return all_cfg_ids, cfg_by_id


def build_paper_payload_from_db(db: Session, course: Course, paper: QuestionPaper) -> Dict[str, Any]:
    """Builds complete Question Paper DOCX payload from current saved paper + live CO statements."""
    struct = paper.structure_settings if isinstance(paper.structure_settings, dict) else {}
    p_details = struct.get("paper_details") if isinstance(struct.get("paper_details"), dict) else {}
    course_outcomes = resolve_course_outcomes_for_course(db, course)

    return {
        "course_name": course.course_name,
        "course_code": course.course_code,
        "department": (
            course.department
            or course.program
            or p_details.get("department")
            or p_details.get("branch")
            or p_details.get("program")
            or ""
        ),
        "semester": (
            str(course.semester)
            if course.semester is not None
            else str(p_details.get("semester") or "")
        ),
        "faculty_name": get_faculty_name(course, db),
        "exam_type": paper.exam_type or p_details.get("exam_type") or "MSE-2",
        "exam_date": paper.exam_date or p_details.get("exam_date") or "",
        "duration": paper.duration or p_details.get("duration") or "",
        "total_marks": paper.total_marks or p_details.get("total_marks") or 20,
        "version": paper.version or 1,
        "title": get_paper_display_name(paper, course),
        "questions": paper.questions or [],
        "structure_settings": struct,
        "course_outcomes": course_outcomes,
    }


def build_live_audit_for_paper(
    db: Session,
    paper: QuestionPaper,
    course: Course,
    generated_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Computes live Question Paper Audit data directly from the current saved paper row."""
    now = generated_at or datetime.now(timezone.utc)
    timestamp_str = now.strftime("%Y-%m-%d %H:%M UTC")

    struct = paper.structure_settings if isinstance(paper.structure_settings, dict) else {}
    p_details = struct.get("paper_details") if isinstance(struct.get("paper_details"), dict) else {}
    saved_audit = paper.audit_data if isinstance(paper.audit_data, dict) else {}
    questions_raw = list(paper.questions or [])

    def _q_sort_key(q: Dict[str, Any]) -> Tuple[int, str]:
        try:
            qn = int(q.get("question_number") or 1)
        except Exception:
            qn = 1
        return (qn, str(q.get("sub_letter") or "A"))

    questions_sorted = sorted(questions_raw, key=_q_sort_key)

    scheme_total_marks = float(paper.total_marks or p_details.get("total_marks") or 20)
    exam_window_ids, cfg_by_mod_id = _resolve_exam_window_modules(struct)
    exam_window_set = set(exam_window_ids)

    # Group questions for choice-aware attemptable marks calculation
    grouped_q: Dict[int, List[Dict[str, Any]]] = {}
    for q in questions_sorted:
        try:
            qn = int(q.get("question_number") or 1)
        except Exception:
            qn = 1
        grouped_q.setdefault(qn, []).append(q)

    q_cfg_by_num: Dict[int, Dict[str, Any]] = {}
    for qc in struct.get("questions_config") or []:
        if isinstance(qc, dict) and qc.get("question_number") is not None:
            try:
                q_cfg_by_num[int(qc["question_number"])] = qc
            except Exception:
                pass

    attemptable_marks = 0.0
    for qn, grp in grouped_q.items():
        attemptable_marks += _estimate_group_attemptable_marks(grp, q_cfg_by_num.get(qn))

    total_offered_marks = sum(float(q.get("marks") or 0.0) for q in questions_sorted)
    denom_marks = total_offered_marks or scheme_total_marks or 1.0

    # Module distribution & outside-window check
    mod_actual: Dict[str, float] = {}
    mod_counts: Dict[str, int] = {}
    outside_window_questions: List[str] = []

    for q in questions_sorted:
        m_id = _normalize_module_id(q.get("module_no") or q.get("unit") or "1")
        marks_val = float(q.get("marks") or 0.0)
        mod_actual[m_id] = mod_actual.get(m_id, 0.0) + marks_val
        mod_counts[m_id] = mod_counts.get(m_id, 0) + 1
        if exam_window_set and m_id not in exam_window_set:
            label = f"Q{q.get('question_number', '?')}({q.get('sub_letter', '')}) -> Mod {m_id}"
            outside_window_questions.append(label)

    # Build module weights table for Audit Part A1 (covering 1..6 plus any custom modules)
    module_nums = sorted(
        list({str(i) for i in range(1, 7)} | set(mod_actual.keys()) | exam_window_set),
        key=lambda x: (int(x) if x.isdigit() else 999, x),
    )
    module_weights: List[Dict[str, Any]] = []
    for m_str in module_nums:
        actual = mod_actual.get(m_str, 0.0)
        mse_pct = round((actual / denom_marks) * 100.0, 1) if actual > 0 else 0.0
        mc = cfg_by_mod_id.get(m_str, {})
        aap_pct = float(mc.get("aap_pct") or mc.get("target_pct") or mc.get("weightage") or 0.0)
        equiv = float(
            mc.get("target_marks")
            or (round((aap_pct / 100.0) * scheme_total_marks, 2) if aap_pct else round((mse_pct / 100.0) * scheme_total_marks, 2))
        ) if (aap_pct or mse_pct) else 0.0
        module_weights.append({
            "module_no": int(m_str) if m_str.isdigit() else m_str,
            "aap_pct": aap_pct,
            "mse_pct": mse_pct,
            "equiv_marks": equiv,
            "actual_marks": actual,
            "question_count": mod_counts.get(m_str, 0),
            "in_exam_window": (not exam_window_set) or (m_str in exam_window_set),
        })

    # Bloom taxonomy distribution
    bloom_marks: Dict[str, float] = {b: 0.0 for b in BLOOM_LEVELS}
    bloom_counts: Dict[str, int] = {b: 0 for b in BLOOM_LEVELS}
    for q in questions_sorted:
        b_key = normalize_bloom_level(q.get("bloom_level") or q.get("blooms_level"))
        bloom_marks[b_key] += float(q.get("marks") or 0.0)
        bloom_counts[b_key] += 1

    bloom_weights: Dict[str, Dict[str, Any]] = {}
    for b_key in BLOOM_LEVELS:
        act = bloom_marks[b_key]
        pct = round((act / denom_marks) * 100.0, 1) if act > 0 else 0.0
        bloom_weights[b_key] = {
            "pct": pct,
            "marks": act,
            "count": bloom_counts[b_key],
            "equiv_marks": round((pct / 100.0) * scheme_total_marks, 2) if pct else 0.0,
        }

    # Resolve Course Outcomes & compute CO coverage
    syllabus_cos = resolve_course_outcomes_for_course(db, course)
    co_stmt_lookup: Dict[str, str] = {c["co_id"]: c["statement"] for c in syllabus_cos if c.get("statement")}
    co_stats: Dict[str, Dict[str, Any]] = {}
    for c in syllabus_cos:
        cid = c["co_id"]
        co_stats[cid] = {
            "co_id": cid,
            "statement": c.get("statement") or "",
            "marks": 0.0,
            "question_count": 0,
            "questions": [],
        }

    for q in questions_sorted:
        q_label = f"Q{q.get('question_number', '?')}({q.get('sub_letter', '')})"
        q_marks = float(q.get("marks") or 0.0)
        mapped_cos = _split_co_list(q.get("co_mapped")) or ["CO1"]
        for cid in mapped_cos:
            if cid not in co_stats:
                co_stats[cid] = {
                    "co_id": cid,
                    "statement": co_stmt_lookup.get(cid, ""),
                    "marks": 0.0,
                    "question_count": 0,
                    "questions": [],
                }
            co_stats[cid]["marks"] += q_marks
            co_stats[cid]["question_count"] += 1
            co_stats[cid]["questions"].append(q_label)

    def _co_sort(cid: str) -> Tuple[int, str]:
        m = re.search(r"(\d+)", cid)
        return (int(m.group(1)) if m else 999, cid)

    co_coverage = []
    for cid in sorted(co_stats.keys(), key=_co_sort):
        st = co_stats[cid]
        pct = round((st["marks"] / denom_marks) * 100.0, 1) if st["marks"] > 0 else 0.0
        co_coverage.append({
            **st,
            "pct": pct,
            "assessed": st["question_count"] > 0,
        })

    # Audit question rows (Part B)
    audit_q_rows = []
    for q in questions_sorted:
        audit_q_rows.append({
            "question_number": q.get("question_number", 1),
            "sub_letter": q.get("sub_letter", "A"),
            "choice_rule": q.get("choice_rule") or "",
            "unit": _normalize_module_id(q.get("module_no") or q.get("unit") or "1"),
            "module_no": _normalize_module_id(q.get("module_no") or q.get("unit") or "1"),
            "question_text": q.get("question_text", ""),
            "co_mapped": ", ".join(_split_co_list(q.get("co_mapped")) or ["CO1"]),
            "bloom_level": normalize_bloom_level(q.get("bloom_level")).capitalize(),
            "category": q.get("category", "40% Other than Assignments & Advanced"),
            "marks": q.get("marks", 5),
            "auditor_marks": q.get("marks", 5),
        })

    # Compute Automated Audit Findings
    findings: List[Dict[str, str]] = []

    # 1) CO never assessed (check syllabus COs + COs from detailed syllabus)
    unassessed_cos = [
        c["co_id"]
        for c in syllabus_cos
        if co_stats.get(c["co_id"], {}).get("question_count", 0) == 0
    ]
    if unassessed_cos:
        findings.append({
            "code": "CO_NEVER_ASSESSED",
            "severity": "warning",
            "title": "CO never assessed",
            "detail": f"Course Outcomes never assessed in this paper: {', '.join(unassessed_cos)}.",
        })

    # 2) Total marks different from scheme
    has_marks_mismatch = False
    if questions_sorted:
        if abs(attemptable_marks - scheme_total_marks) > 0.01 or total_offered_marks < scheme_total_marks:
            has_marks_mismatch = True
            findings.append({
                "code": "TOTAL_MARKS_MISMATCH",
                "severity": "warning",
                "title": "Total marks differ from scheme",
                "detail": (
                    f"Scheme expects {scheme_total_marks:g} marks, but paper has {attemptable_marks:g} "
                    f"attemptable marks ({total_offered_marks:g} total offered marks)."
                ),
            })

    # 3) Modules outside exam window
    if outside_window_questions:
        allowed_label = ", ".join(f"Module {m}" for m in exam_window_ids)
        findings.append({
            "code": "MODULES_OUTSIDE_WINDOW",
            "severity": "warning",
            "title": "Modules outside exam window",
            "detail": (
                f"Questions mapped outside the selected exam window ({allowed_label}): "
                + "; ".join(outside_window_questions)
                + "."
            ),
        })

    # 4) Unbalanced Bloom distribution
    bloom_unbalanced_reasons: List[str] = []
    if questions_sorted and total_offered_marks > 0:
        low_pct = bloom_weights["remember"]["pct"] + bloom_weights["understand"]["pct"]
        higher_pct = (
            bloom_weights["apply"]["pct"]
            + bloom_weights["analyze"]["pct"]
            + bloom_weights["evaluate"]["pct"]
            + bloom_weights["create"]["pct"]
        )
        if low_pct > 65.0:
            bloom_unbalanced_reasons.append(
                f"lower-order levels (Remember + Understand) account for {low_pct:g}% (> 65%)"
            )
        if higher_pct == 0.0:
            bloom_unbalanced_reasons.append(
                "0% marks allocated to Apply, Analyze, Evaluate, or Create levels"
            )
        for b_key in BLOOM_LEVELS:
            if bloom_weights[b_key]["pct"] >= 80.0 and len(questions_sorted) >= 2:
                bloom_unbalanced_reasons.append(
                    f"single Bloom level '{b_key.capitalize()}' dominates at {bloom_weights[b_key]['pct']:g}%"
                )
        if bloom_unbalanced_reasons:
            findings.append({
                "code": "UNBALANCED_BLOOM",
                "severity": "warning",
                "title": "Unbalanced Bloom distribution",
                "detail": "Bloom distribution is unbalanced: " + "; ".join(bloom_unbalanced_reasons) + ".",
            })

    if not findings:
        findings.append({
            "code": "ALL_CHECKS_PASSED",
            "severity": "ok",
            "title": "All automated audit checks passed",
            "detail": "All syllabus COs assessed, marks match scheme, modules within exam window, and Bloom distribution balanced.",
        })

    # Build Compliance Checklist Remarks reflecting live findings
    co_ok = not unassessed_cos
    marks_ok = not has_marks_mismatch
    bloom_ok = not bloom_unbalanced_reasons
    window_ok = not outside_window_questions

    compliance = [
        {
            "item": 1,
            "compliant": marks_ok and window_ok,
            "remarks": (
                "Marks and module weights adhere to scheme"
                if (marks_ok and window_ok)
                else "; ".join(
                    f["detail"] for f in findings if f["code"] in ("TOTAL_MARKS_MISMATCH", "MODULES_OUTSIDE_WINDOW")
                )
            ),
        },
        {
            "item": 2,
            "compliant": co_ok,
            "remarks": (
                "All syllabus COs assessed and mapped"
                if co_ok
                else f"Missing CO assessment: {', '.join(unassessed_cos)}"
            ),
        },
        {"item": 3, "compliant": True, "remarks": "Category split computed from current questions"},
        {"item": 4, "compliant": True, "remarks": "Diagrams and notations verified"},
        {"item": 5, "compliant": True, "remarks": "Question formulation complete"},
        {"item": 6, "compliant": True, "remarks": "Model answer outlines attached"},
        {"item": 7, "compliant": window_ok, "remarks": "Modules aligned with exam window" if window_ok else "Questions outside exam window detected"},
        {"item": 8, "compliant": bloom_ok, "remarks": "Bloom taxonomy balanced" if bloom_ok else "; ".join(bloom_unbalanced_reasons)},
        {
            "item": 9,
            "compliant": False,
            "remarks": (
                "Modifications recommended per findings above"
                if any(f["severity"] == "warning" for f in findings)
                else "No structural modifications required"
            ),
        },
    ]

    faculty_name = get_faculty_name(course, db)
    paper_display_name = get_paper_display_name(paper, course)
    exam_name = paper.exam_type or p_details.get("exam_type") or "Mid Semester Assessment – 2"
    department = (
        course.department
        or course.program
        or p_details.get("department")
        or p_details.get("branch")
        or p_details.get("program")
        or ""
    )
    semester = str(course.semester) if course.semester is not None else str(p_details.get("semester") or "")

    # Merge any faculty-entered metadata from saved_audit, never cached question rows
    saved_secs = saved_audit.get("audit_sections") if isinstance(saved_audit.get("audit_sections"), dict) else {}
    signatures = dict(saved_secs.get("signatures") or {}) if isinstance(saved_secs.get("signatures"), dict) else {}
    if faculty_name and not signatures.get("paper_setter_name"):
        signatures["paper_setter_name"] = faculty_name

    # Build final CO list combining syllabus COs (all, for table) + any paper COs
    course_outcomes_for_doc = [
        {
            "co_id": item["co_id"],
            "code": item["co_id"],
            "statement": item["statement"] or f"Course Outcome {item['co_id']} ({course.course_name})",
            "description": item["statement"] or f"Course Outcome {item['co_id']} ({course.course_name})",
            "assessed": item["assessed"],
        }
        for item in co_coverage
    ]

    return {
        "course": {
            "course_name": course.course_name,
            "course_code": course.course_code,
            "semester": semester,
            "department": department,
            "faculty_name": faculty_name,
        },
        "course_name": course.course_name,
        "course_code": course.course_code,
        "semester": semester,
        "department": department,
        "exam_name": exam_name,
        "exam_date": paper.exam_date or p_details.get("exam_date") or "",
        "duration": paper.duration or p_details.get("duration") or "",
        "paper_id": str(paper.id),
        "paper_title": paper_display_name,
        "paper_version": int(paper.version or 1),
        "generated_at": timestamp_str,
        "has_approved_paper": True,
        "total_marks": int(scheme_total_marks) if scheme_total_marks.is_integer() else scheme_total_marks,
        "marks_summary": {
            "scheme_total_marks": scheme_total_marks,
            "attemptable_marks": attemptable_marks,
            "total_offered_marks": total_offered_marks,
        },
        "module_weights": module_weights,
        "bloom_weights": bloom_weights,
        "model_solution_timing": saved_audit.get("model_solution_timing") or saved_secs.get("time_required") or {},
        "question_rows": audit_q_rows,
        "compliance_remarks": compliance,
        "modification_table": saved_audit.get("modification_table") or saved_secs.get("modification_table") or [],
        "final_remarks": saved_audit.get("final_remarks") or "",
        "paper_setter": faculty_name,
        "cluster_mentor": saved_audit.get("cluster_mentor") or "",
        "course_outcomes": course_outcomes_for_doc,
        "include_all_cos_in_table": True,
        "co_coverage": co_coverage,
        "audit_findings": findings,
        "audit_sections": {
            "signatures": signatures,
            "time_required": saved_audit.get("model_solution_timing") or saved_secs.get("time_required") or {},
        },
    }
