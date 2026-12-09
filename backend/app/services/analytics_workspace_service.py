"""
Read-only, RBAC-scoped, content-hash cached Analytics Workspace Service.

Aggregates single-source-of-truth metrics strictly from stored CourseCraft artifacts:
- CO-PO/PSO mappings (`derived_mappings` / `compute_mappings`, exact "n/N" counts & LO-PI tags)
- Bloom's Taxonomy targets & actuals (`audit.part_a2_blooms_table` + `QuestionPaper.questions` + COs)
- Module hours, credits & ISA/MSE/ESE weightage (`confirmed_structure_facts` + canonical modules)
- Assessment coverage matrix (`module × CO/Bloom`) & Syllabus -> CO -> Assessment Sankey
- AAP Section 4 verification quality (`section_4_resources` + `verification_audit` / cache + `--` missing report)
- Review workflow progress (`ReviewSubmission` + `ReviewComment` + canonical section approvals)
- Assignment cohort batch analytics (`AssignmentBatch` + `AssignmentDivision` + `AssignmentItem`)
- Multi-course comparative small-multiples
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import uuid
from collections import Counter, OrderedDict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.paths import VERIFICATION_CACHE_DIR
from app.models.aap_section import AAPSection
from app.models.assignment import AssignmentBatch, AssignmentDivision, AssignmentItem
from app.models.course import Course
from app.models.detailed_syllabus import DetailedSyllabus
from app.models.question_paper import QuestionPaper
from app.models.review import ClusterMembership, ReviewComment, ReviewSubmission
from app.models.user import User
from app.services.review_workflow_service import get_user_roles

_CACHE_LOCK = threading.Lock()
_WORKSPACE_CACHE: OrderedDict[str, Dict[str, Any]] = OrderedDict()
_SUMMARIES_CACHE: OrderedDict[str, List[Dict[str, Any]]] = OrderedDict()
_MAX_CACHE_ENTRIES = 64

BLOOM_LEVELS = ["Remember", "Understand", "Apply", "Analyze", "Evaluate", "Create"]
BLOOM_SHORT = {
    "Remember": "L1",
    "Understand": "L2",
    "Apply": "L3",
    "Analyze": "L4",
    "Evaluate": "L5",
    "Create": "L6",
}

PO_COLS = [f"PO{i}" for i in range(1, 13)]
PSO_COLS = [f"PSO{i}" for i in range(1, 4)]

SECTION_4_DEFS: List[Tuple[str, str, str]] = [
    ("4.a", "textbooks", "Textbooks"),
    ("4.b", "reference_books", "Reference Books"),
    ("4.c", "ebooks", "E-books"),
    ("4.d", "research_papers", "Research Papers"),
    ("4.e", "problem_statements", "Problem Statements"),
    ("4.f", "companies", "Industry / Companies"),
    ("4.g", "guest_speakers", "Guest Speakers"),
    ("4.h", "technical_competitions", "Technical Competitions"),
    ("4.i", "faculty_top_schools", "Top University Faculty"),
    ("4.j", "module_best_resources", "Module Best Resources"),
    ("4.k", "top_university_courses", "Top University Courses"),
    ("4.l", "certifications", "Certifications"),
    ("4.m", "refresher_training", "Refresher Training"),
    ("4.n", "best_practices", "Best Practices"),
    ("4.o", "web_links", "NPTEL / Web Links"),
    ("4.p", "mooc_courses", "MOOC Courses"),
]

_SEC_CODE_BY_KEY = {k: code for code, k, _ in SECTION_4_DEFS}


def _norm_bloom(raw: Any) -> Optional[str]:
    s = str(raw or "").strip().lower()
    if not s:
        return None
    for b in BLOOM_LEVELS:
        if b.lower() in s:
            return b
    if s in ("l1", "1"):
        return "Remember"
    if s in ("l2", "2"):
        return "Understand"
    if s in ("l3", "3"):
        return "Apply"
    if s in ("l4", "4"):
        return "Analyze"
    if s in ("l5", "5"):
        return "Evaluate"
    if s in ("l6", "6"):
        return "Create"
    return None


def _parse_nn_cell(val: Any, fallback_den: int = 0) -> Tuple[int, int, str]:
    if val is None or val == "":
        return 0, fallback_den, ""
    if isinstance(val, (int, float)):
        n = int(val)
        return n, fallback_den, (f"{n}/{fallback_den}" if n > 0 and fallback_den > 0 else (str(n) if n > 0 else ""))
    s = str(val).strip()
    if not s:
        return 0, fallback_den, ""
    m = re.match(r"^\s*(\d+)\s*/\s*(\d+)\s*$", s)
    if m:
        n, d = int(m.group(1)), int(m.group(2))
        return n, d, f"{n}/{d}"
    if s.isdigit():
        n = int(s)
        return n, fallback_den, (f"{n}/{fallback_den}" if n > 0 and fallback_den > 0 else str(n))
    return 0, fallback_den, s


def _resolve_accessible_courses(
    db: Session,
    user: User,
    *,
    scope: str = "faculty",
    course_id: Optional[str] = None,
    semester: Optional[str] = None,
) -> List[Course]:
    scope_clean = (scope or "faculty").strip().lower()
    if scope_clean == "mentor":
        roles = get_user_roles(db, user)
        cluster_ids = [
            m.cluster_id
            for m in db.query(ClusterMembership)
            .filter(ClusterMembership.user_id == user.id, ClusterMembership.role == "mentor")
            .all()
        ]
        if "cluster_mentor" not in roles and not cluster_ids:
            raise HTTPException(status_code=403, detail="Cluster Mentor access required")
        if not cluster_ids:
            return []
        subs = (
            db.query(ReviewSubmission)
            .filter(
                ReviewSubmission.cluster_id.in_(cluster_ids),
                ReviewSubmission.status != "withdrawn",
            )
            .all()
        )
        allowed_ids = list({s.course_id for s in subs})
        if course_id:
            try:
                cid = uuid.UUID(course_id)
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid course_id")
            if cid not in allowed_ids:
                c_exists = db.get(Course, cid)
                if not c_exists:
                    raise HTTPException(status_code=404, detail="Course not found")
                raise HTTPException(status_code=403, detail="Not authorized to view analytics for this course")
        if not allowed_ids:
            return []
        q = db.query(Course).filter(Course.id.in_(allowed_ids))
    else:
        if course_id:
            try:
                cid = uuid.UUID(course_id)
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid course_id")
            c_obj = db.get(Course, cid)
            if not c_obj:
                raise HTTPException(status_code=404, detail="Course not found")
            if c_obj.user_id != user.id:
                raise HTTPException(status_code=403, detail="Not authorized to view analytics for this course")
        q = db.query(Course).filter(Course.user_id == user.id)

    courses = q.order_by(Course.updated_at.desc().nullslast(), Course.created_at.desc()).all()
    if semester and semester.strip().lower() not in ("", "all"):
        sem_clean = semester.strip().lower()
        courses = [c for c in courses if str(c.semester or "").strip().lower() == sem_clean]
    return courses


def _load_course_bundle(db: Session, course: Course) -> Dict[str, Any]:
    secs = db.query(AAPSection).filter(AAPSection.course_id == course.id).all()
    qps = (
        db.query(QuestionPaper)
        .filter(QuestionPaper.course_id == course.id)
        .order_by(QuestionPaper.updated_at.desc().nullslast(), QuestionPaper.created_at.desc())
        .all()
    )
    batches = (
        db.query(AssignmentBatch)
        .filter(AssignmentBatch.course_id == course.id)
        .order_by(AssignmentBatch.created_at.desc())
        .all()
    )
    revs = (
        db.query(ReviewSubmission)
        .filter(ReviewSubmission.course_id == course.id, ReviewSubmission.status != "withdrawn")
        .order_by(ReviewSubmission.submitted_at.desc())
        .all()
    )
    ds_rows = (
        db.query(DetailedSyllabus)
        .filter(DetailedSyllabus.course_id == course.id)
        .order_by(DetailedSyllabus.version.desc())
        .all()
    )
    return {"secs": secs, "qps": qps, "batches": batches, "revs": revs, "ds_rows": ds_rows}


def _course_fingerprint(db: Session, courses: List[Course], selected_course_id: Optional[str]) -> str:
    parts: List[str] = [f"{c.id}:{c.updated_at}" for c in courses]
    if selected_course_id:
        try:
            cid = uuid.UUID(selected_course_id)
            sec_cnt, sec_max = db.query(func.count(AAPSection.id), func.max(AAPSection.updated_at)).filter(AAPSection.course_id == cid).one()
            qp_cnt, qp_max = db.query(func.count(QuestionPaper.id), func.max(QuestionPaper.updated_at)).filter(QuestionPaper.course_id == cid).one()
            bat_cnt = db.query(func.count(AssignmentBatch.id)).filter(AssignmentBatch.course_id == cid).scalar() or 0
            rev_cnt = db.query(func.count(ReviewSubmission.id)).filter(ReviewSubmission.course_id == cid).scalar() or 0
            cm_cnt = (
                db.query(func.count(ReviewComment.id))
                .join(ReviewSubmission, ReviewComment.submission_id == ReviewSubmission.id)
                .filter(ReviewSubmission.course_id == cid)
                .scalar()
                or 0
            )
            parts.append(f"sel={cid}:s={sec_cnt}:{sec_max}:q={qp_cnt}:{qp_max}:b={bat_cnt}:r={rev_cnt}:c={cm_cnt}")
        except Exception:
            pass
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:24]


def _extract_mappings_source_of_truth(course: Course, secs: List[AAPSection]) -> Dict[str, Any]:
    """
    Read exact mapping tables without altering DB state:
    Priority matches export/generation pipeline:
      1. context_snapshot['derived_mappings'] (exact output of compute_mappings / approved DS copy)
      2. aap_section(document_type='mapping', section_key='curriculum_mapping') chain + compute_mappings
      3. fallback compute_mappings(context) from DB sections (read-only)
    """
    from app.services.assembly_service import build_context_from_db
    from app.services.catalogue_service import get_catalogue
    from app.services.mapping_engine import compute_mappings

    snap = course.context_snapshot if isinstance(course.context_snapshot, dict) else {}
    sec_by_doc: Dict[Tuple[str, str], Any] = {}
    for s in secs:
        dt = (s.document_type or "aap").strip() or "aap"
        sec_by_doc[(dt, s.section_key)] = s.content

    dm = snap.get("derived_mappings") if isinstance(snap.get("derived_mappings"), dict) else None
    if not dm or not dm.get("co_po"):
        ctx = build_context_from_db(course, secs, allow_external_network=False)
        dm = ctx.get("derived_mappings") if isinstance(ctx.get("derived_mappings"), dict) else None
        if not dm or not dm.get("co_po"):
            map_sec = sec_by_doc.get(("mapping", "curriculum_mapping"))
            if isinstance(map_sec, dict):
                chain = map_sec.get("chain") or (map_sec if "learning_outcomes" in map_sec else None)
                if chain:
                    ctx["curriculum_mapping"] = chain
            prog = course.program or (snap.get("course") or {}).get("program")
            cat = get_catalogue(prog)
            if cat and (ctx.get("canonical_modules") or ctx.get("modules")):
                dm = compute_mappings(ctx, cat)

    dm = dm if isinstance(dm, dict) else {}
    co_po = dm.get("co_po") if isinstance(dm.get("co_po"), dict) else {}
    co_pso = dm.get("co_pso") if isinstance(dm.get("co_pso"), dict) else {}

    # Fallback: read aap.co_po_mapping / aap.co_pso_mapping list ONLY if compute_mappings had nothing
    if not co_po:
        raw_copo = sec_by_doc.get(("aap", "co_po_mapping")) or snap.get("co_po_mapping")
        if isinstance(raw_copo, list):
            co_po = {}
            for row in raw_copo:
                if isinstance(row, dict) and (row.get("co_id") or row.get("co")):
                    co_id = str(row.get("co_id") or row.get("co"))
                    co_po[co_id] = row.get("mappings") if isinstance(row.get("mappings"), dict) else {}
    if not co_pso:
        raw_copso = sec_by_doc.get(("aap", "co_pso_mapping")) or snap.get("co_pso_mapping")
        if isinstance(raw_copso, list):
            co_pso = {}
            for row in raw_copso:
                if isinstance(row, dict) and (row.get("co_id") or row.get("co")):
                    co_id = str(row.get("co_id") or row.get("co"))
                    co_pso[co_id] = row.get("mappings") if isinstance(row.get("mappings"), dict) else {}

    # Extract CO metadata (descriptions, Bloom levels, modules)
    co_defs = (
        sec_by_doc.get(("aap", "course_outcomes"))
        or sec_by_doc.get(("detailed_syllabus", "course_outcomes"))
        or snap.get("course_outcomes")
        or []
    )
    co_descriptions: Dict[str, str] = {}
    co_blooms: Dict[str, str] = {}
    if isinstance(co_defs, list):
        for i, co in enumerate(co_defs):
            if isinstance(co, dict):
                k = str(co.get("co_id") or co.get("co_code") or co.get("code") or f"CO{i+1}").strip()
                co_descriptions[k] = str(co.get("statement") or co.get("description") or "").strip()
                bl = _norm_bloom(co.get("blooms_level") or co.get("bloom_level"))
                if bl:
                    co_blooms[k] = bl
            else:
                txt = str(co or "").strip()
                k = txt.split(":", 1)[0].strip() if ":" in txt else f"CO{i+1}"
                co_descriptions[k] = txt

    co_keys = dm.get("co_keys") if isinstance(dm.get("co_keys"), list) and dm.get("co_keys") else sorted(
        set(list(co_po.keys()) + list(co_pso.keys()) + list(co_descriptions.keys())),
        key=lambda x: (int(re.search(r"\d+", x).group()) if re.search(r"\d+", x) else 99, x),
    )

    total_los = int(dm.get("total_los") or 0)
    if total_los == 0:
        # Infer denominator N from any "n/N" cell if present
        for row in co_po.values():
            if isinstance(row, dict):
                for val in row.values():
                    _, d, _ = _parse_nn_cell(val, 0)
                    if d > 0:
                        total_los = d
                        break
            if total_los > 0:
                break

    # Extract LO -> PI detail list grouped by (CO, PO) and (CO, PSO) for tooltips
    lo_rows = dm.get("LOs") or dm.get("lo_rows_formatted") or dm.get("learning_outcomes") or []
    co_to_los = dm.get("co_to_los") if isinstance(dm.get("co_to_los"), dict) else {}
    co_lo_pi = dm.get("co_lo_pi") if isinstance(dm.get("co_lo_pi"), dict) else {}

    tags_by_co: Dict[str, List[str]] = {ck: [] for ck in co_keys}
    tags_by_co_col: Dict[Tuple[str, str], List[str]] = {}

    if isinstance(lo_rows, list) and lo_rows:
        for lo in lo_rows:
            if not isinstance(lo, dict):
                continue
            lo_id = str(lo.get("lo_id") or lo.get("id") or "").strip()
            stmt = str(lo.get("statement") or lo.get("description") or "").strip()
            pis = lo.get("pi_tags") or lo.get("pis") or ([] if not lo.get("primary_pi") else [lo.get("primary_pi")])
            if isinstance(pis, str):
                pis = [p.strip() for p in re.split(r"[,;]+", pis) if p.strip()]
            co_list = lo.get("co_tags") or lo.get("cos") or ([] if not lo.get("co_id") else [lo.get("co_id")])
            if isinstance(co_list, str):
                co_list = [c.strip() for c in re.split(r"[,;]+", co_list) if c.strip()]
            primary_po = str(lo.get("primary_po") or lo.get("po") or "").strip().upper()
            primary_pso = str(lo.get("pso_tag") or lo.get("pso") or "").strip().upper()
            pi_str = ", ".join(str(p) for p in pis) if pis else ""
            snippet = f"{lo_id}{' [' + pi_str + ']' if pi_str else ''}: {stmt[:90]}"
            for ck in co_list:
                ck_u = str(ck).strip().upper()
                tags_by_co.setdefault(ck_u, []).append(snippet)
                if primary_po:
                    tags_by_co_col.setdefault((ck_u, primary_po), []).append(snippet)
                for p in pis:
                    m_po = re.match(r"^\s*(\d{1,2})\.", str(p))
                    if m_po:
                        po_col = f"PO{int(m_po.group(1))}"
                        if snippet not in tags_by_co_col.get((ck_u, po_col), []):
                            tags_by_co_col.setdefault((ck_u, po_col), []).append(snippet)
                if primary_pso:
                    tags_by_co_col.setdefault((ck_u, primary_pso), []).append(snippet)

    if not any(tags_by_co.values()) and co_lo_pi:
        for ck, raw_txt in co_lo_pi.items():
            lines = [ln.strip() for ln in str(raw_txt or "").splitlines() if ln.strip()]
            tags_by_co[ck] = lines[:10]

    co_module_map = dm.get("co_module_map") if isinstance(dm.get("co_module_map"), dict) else {}

    po_cells: List[Dict[str, Any]] = []
    pso_cells: List[Dict[str, Any]] = []
    sankey_links: List[Dict[str, Any]] = []
    mapped_cos = set()

    for ck in co_keys:
        row_po = co_po.get(ck) if isinstance(co_po.get(ck), dict) else {}
        for col in PO_COLS:
            n, d, raw = _parse_nn_cell(row_po.get(col), total_los)
            den = d or total_los
            ratio = round(n / den, 4) if den > 0 and n > 0 else 0.0
            if n > 0:
                mapped_cos.add(ck)
                sankey_links.append({"source": ck, "target": col, "value": n, "N": den, "raw": raw})
            cell_tags = tags_by_co_col.get((ck, col)) or (tags_by_co.get(ck, [])[:4] if n > 0 else [])
            po_cells.append({
                "co": ck,
                "col": col,
                "raw": raw,
                "n": n,
                "N": den,
                "ratio": ratio,
                "lo_pi_tags": cell_tags[:6],
            })

        row_pso = co_pso.get(ck) if isinstance(co_pso.get(ck), dict) else {}
        for col in PSO_COLS:
            n, d, raw = _parse_nn_cell(row_pso.get(col), total_los)
            den = d or total_los
            ratio = round(n / den, 4) if den > 0 and n > 0 else 0.0
            cell_tags = tags_by_co_col.get((ck, col)) or (tags_by_co.get(ck, [])[:4] if n > 0 else [])
            pso_cells.append({
                "co": ck,
                "col": col,
                "raw": raw,
                "n": n,
                "N": den,
                "ratio": ratio,
                "lo_pi_tags": cell_tags[:6],
            })

    return {
        "co_keys": co_keys,
        "co_descriptions": co_descriptions,
        "co_blooms": co_blooms,
        "co_modules": co_module_map,
        "po_cols": PO_COLS,
        "pso_cols": PSO_COLS,
        "total_los": total_los,
        "mapped_cos_count": len(mapped_cos),
        "po_cells": po_cells,
        "pso_cells": pso_cells,
        "sankey_links": sankey_links,
    }


def _extract_bloom_and_coverage(
    course: Course,
    secs: List[AAPSection],
    qps: List[QuestionPaper],
    batches: List[AssignmentBatch],
    co_map: Dict[str, Any],
    modules: List[Dict[str, Any]],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    sec_by_doc = {((s.document_type or "aap").strip() or "aap", s.section_key): s.content for s in secs}

    # 1. CO Bloom counts
    co_bloom_counts: Counter[str] = Counter()
    for ck in co_map["co_keys"]:
        bl = co_map["co_blooms"].get(ck)
        if bl:
            co_bloom_counts[bl] += 1

    # 2. Target vs Actual from Question Paper Audit (`part_a2_blooms_table`)
    aud_a2 = sec_by_doc.get(("audit", "part_a2_blooms_table"))
    audit_by_level: Dict[str, Dict[str, float]] = {}
    if isinstance(aud_a2, list):
        for row in aud_a2:
            if not isinstance(row, dict):
                continue
            lvl = _norm_bloom(row.get("blooms_level") or row.get("level"))
            if lvl:
                audit_by_level[lvl] = {
                    "target_pct": float(row.get("target_pct") or 0.0),
                    "equiv_marks": float(row.get("equiv_marks") or 0.0),
                    "actual_marks": float(row.get("actual_marks") or 0.0),
                }

    # 3. Live Question Paper questions & audit question rows
    active_qp = next((qp for qp in qps if qp.questions), None)
    qp_questions = list(active_qp.questions or []) if active_qp else []
    if not qp_questions:
        aud_qrows = sec_by_doc.get(("audit", "part_b_question_rows"))
        if isinstance(aud_qrows, list):
            qp_questions = [q for q in aud_qrows if isinstance(q, dict)]

    qp_bloom_marks: Counter[str] = Counter()
    qp_bloom_counts: Counter[str] = Counter()
    mod_co_marks: Dict[Tuple[int, str], Dict[str, Any]] = {}
    by_co_bloom: Dict[str, Counter[str]] = {ck: Counter() for ck in co_map["co_keys"]}
    by_mod_bloom: Dict[int, Counter[str]] = {}

    total_qp_marks = 0.0
    for q in qp_questions:
        if not isinstance(q, dict):
            continue
        marks = float(q.get("marks") or 0.0)
        total_qp_marks += marks
        bl = _norm_bloom(q.get("bloom_level") or q.get("blooms_level")) or "Understand"
        qp_bloom_marks[bl] += marks
        qp_bloom_counts[bl] += 1

        try:
            m_no = int(re.search(r"\d+", str(q.get("module_no") or q.get("unit") or "1")).group())
        except Exception:
            m_no = 1
        co_raw = str(q.get("co_mapped") or q.get("co") or "").strip().upper()
        co_list = [p.strip() for p in re.split(r"[,;/]+", co_raw) if p.strip()] or ["CO1"]

        by_mod_bloom.setdefault(m_no, Counter())[bl] += marks
        per_co_share = marks / max(1, len(co_list))
        for ck in co_list:
            by_co_bloom.setdefault(ck, Counter())[bl] += per_co_share
            slot = mod_co_marks.setdefault((m_no, ck), {"marks": 0.0, "question_count": 0, "blooms": set()})
            slot["marks"] += per_co_share
            slot["question_count"] += 1
            slot["blooms"].add(bl)

    total_audit_actual = sum(v["actual_marks"] for v in audit_by_level.values())
    target_vs_actual: List[Dict[str, Any]] = []
    gaps: List[str] = []
    hots_marks = 0.0
    for lvl in BLOOM_LEVELS:
        aud = audit_by_level.get(lvl) or {}
        actual_m = aud.get("actual_marks", qp_bloom_marks.get(lvl, 0.0))
        denom = total_audit_actual if total_audit_actual > 0 else total_qp_marks
        actual_pct = round((actual_m / denom) * 100.0, 1) if denom > 0 else 0.0
        target_pct = float(aud.get("target_pct", 0.0))
        equiv_m = float(aud.get("equiv_marks", 0.0))
        q_cnt = int(qp_bloom_counts.get(lvl, 0))
        c_cnt = int(co_bloom_counts.get(lvl, 0))
        if actual_pct == 0.0 and c_cnt == 0:
            gaps.append(lvl)
        if lvl in ("Apply", "Analyze", "Evaluate", "Create"):
            hots_marks += actual_m
        target_vs_actual.append({
            "level": lvl,
            "short_label": BLOOM_SHORT[lvl],
            "co_count": c_cnt,
            "target_pct": round(target_pct, 1),
            "equiv_marks": round(equiv_m, 2),
            "actual_marks": round(actual_m, 2),
            "actual_pct": actual_pct,
            "qp_question_count": q_cnt,
            "qp_marks": round(qp_bloom_marks.get(lvl, 0.0), 2),
        })

    by_co_rows = [
        {
            "co": ck,
            "co_bloom": co_map["co_blooms"].get(ck) or "—",
            "qp_marks": round(sum(by_co_bloom.get(ck, Counter()).values()), 1),
            "blooms": {lvl: round(by_co_bloom.get(ck, Counter()).get(lvl, 0.0), 1) for lvl in BLOOM_LEVELS},
        }
        for ck in co_map["co_keys"]
    ]
    by_mod_rows = [
        {
            "module_no": m["module_no"],
            "module_title": m["title"],
            "total_marks": round(sum(by_mod_bloom.get(m["module_no"], Counter()).values()), 1),
            "blooms": {lvl: round(by_mod_bloom.get(m["module_no"], Counter()).get(lvl, 0.0), 1) for lvl in BLOOM_LEVELS},
        }
        for m in modules
    ]

    # Matrix (Modules × COs) + Empty gaps + 3-stage Sankey (Modules -> COs -> Assessments)
    co_keys = co_map["co_keys"] or [f"CO{i}" for i in range(1, 7)]
    matrix_rows = []
    empty_gaps: List[str] = []
    sankey_nodes: List[Dict[str, Any]] = []
    sankey_links: List[Dict[str, Any]] = []
    co_mod_map = co_map.get("co_modules") or {}

    for m in modules:
        mno = m["module_no"]
        sankey_nodes.append({"id": f"MOD{mno}", "label": f"M{mno}: {m['title'][:26]}", "stage": "module", "module_no": mno})
        cells = []
        for ck in co_keys:
            slot = mod_co_marks.get((mno, ck))
            m_val = round(slot["marks"], 1) if slot else 0.0
            q_cnt = int(slot["question_count"]) if slot else 0
            expected_by_map = mno in [int(x) for x in (co_mod_map.get(ck) or []) if str(x).isdigit()]
            if expected_by_map and m_val == 0.0 and qp_questions:
                empty_gaps.append(f"Module {mno} × {ck} has mapped LOs but 0 exam marks")
            cells.append({
                "co": ck,
                "marks": m_val,
                "question_count": q_cnt,
                "blooms": sorted(slot["blooms"]) if slot else [],
                "mapped_expected": expected_by_map,
                "is_gap": bool(expected_by_map and m_val == 0.0),
            })
            if expected_by_map or m_val > 0:
                sankey_links.append({
                    "source": f"MOD{mno}",
                    "target": ck,
                    "value": max(1, m_val if m_val > 0 else m.get("hours") or 2),
                    "co": ck,
                    "module_no": mno,
                })
        matrix_rows.append({"module_no": mno, "module_title": m["title"], "cells": cells})

    for ck in co_keys:
        sankey_nodes.append({"id": ck, "label": ck, "stage": "co", "co": ck})

    # Assessment nodes: Question Paper buckets + Assignment batches
    has_qp_node = False
    for q in qp_questions:
        if not isinstance(q, dict):
            continue
        has_qp_node = True
        co_raw = str(q.get("co_mapped") or "CO1").strip().upper()
        for ck in [p.strip() for p in re.split(r"[,;/]+", co_raw) if p.strip()]:
            if ck in co_keys:
                sankey_links.append({
                    "source": ck,
                    "target": "ASSESS_QP",
                    "value": max(1.0, float(q.get("marks") or 1.0)),
                    "co": ck,
                })
    if has_qp_node:
        sankey_nodes.append({
            "id": "ASSESS_QP",
            "label": f"Question Paper ({int(total_qp_marks)}m)",
            "stage": "assessment",
        })

    for idx_b, b in enumerate(batches[:4]):
        bid = f"ASSESS_BATCH_{idx_b}"
        sankey_nodes.append({
            "id": bid,
            "label": f"{b.assignment_type or 'Assignment'}: {b.title[:22]}",
            "stage": "assessment",
        })
        targets = [t.strip().upper() for t in re.split(r"[,;\s]+", str(b.co_target or "")) if t.strip().upper() in co_keys]
        if not targets:
            targets = co_keys[:2]
        for ck in targets:
            sankey_links.append({"source": ck, "target": bid, "value": float(b.total_marks or 10), "co": ck})

    # Collapse duplicate Sankey links cleanly by (source, target)
    merged_links: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for lnk in sankey_links:
        key = (lnk["source"], lnk["target"])
        if key not in merged_links:
            merged_links[key] = dict(lnk)
        else:
            merged_links[key]["value"] = round(merged_links[key]["value"] + lnk["value"], 1)

    denom_total = total_audit_actual if total_audit_actual > 0 else total_qp_marks
    hots_pct = round((hots_marks / denom_total) * 100.0, 1) if denom_total > 0 else 0.0

    bloom_analytics = {
        "levels": BLOOM_LEVELS,
        "target_vs_actual": target_vs_actual,
        "by_co": by_co_rows,
        "by_module": by_mod_rows,
        "gaps": gaps,
        "hots_pct": hots_pct,
        "has_qp_audit": bool(audit_by_level or qp_questions),
    }
    assessment_coverage = {
        "co_cols": co_keys,
        "matrix_rows": matrix_rows,
        "empty_gaps": empty_gaps,
        "has_qp": bool(qp_questions),
        "sankey": {"nodes": sankey_nodes, "links": list(merged_links.values())},
    }
    return bloom_analytics, assessment_coverage


def _extract_hours_and_weightage(
    course: Course,
    secs: List[AAPSection],
    co_map: Dict[str, Any],
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    from app.services.generators.base_generator import get_canonical_modules

    snap = course.context_snapshot if isinstance(course.context_snapshot, dict) else {}
    sec_by_doc = {((s.document_type or "aap").strip() or "aap", s.section_key): s.content for s in secs}

    raw_mods = snap.get("canonical_modules") or snap.get("modules") or []
    ds_mods = sec_by_doc.get(("detailed_syllabus", "modules"))
    if not raw_mods and isinstance(ds_mods, dict):
        raw_mods = ds_mods.get("modules") or []
    elif not raw_mods and isinstance(ds_mods, list):
        raw_mods = ds_mods

    ctx_tmp = dict(snap)
    ctx_tmp["modules"] = raw_mods
    can_mods = get_canonical_modules(ctx_tmp) or (raw_mods if isinstance(raw_mods, list) else [])

    # Invert CO -> Modules so each module knows its mapped COs
    mod_to_cos: Dict[int, List[str]] = {}
    for ck, mlist in (co_map.get("co_modules") or {}).items():
        if isinstance(mlist, list):
            for mno in mlist:
                try:
                    mod_to_cos.setdefault(int(mno), []).append(ck)
                except Exception:
                    pass

    modules: List[Dict[str, Any]] = []
    total_hours = 0
    for idx, m in enumerate(can_mods):
        if not isinstance(m, dict):
            continue
        mno = int(m.get("module_no") or (idx + 1))
        hrs = int(m.get("hours") or 0)
        total_hours += hrs
        topics = m.get("topics") if isinstance(m.get("topics"), list) else []
        if not topics and isinstance(m.get("content"), str):
            topics = [t.strip() for t in re.split(r"[,;\n]+", m["content"]) if t.strip()]
        modules.append({
            "module_no": mno,
            "title": str(m.get("title") or f"Module {mno}"),
            "hours": hrs,
            "topic_count": len(topics),
            "topics": [str(t) for t in topics[:20]],
            "mapped_cos": sorted(set(mod_to_cos.get(mno, []))),
        })

    for m in modules:
        m["pct_hours"] = round((m["hours"] / total_hours) * 100.0, 1) if total_hours > 0 else 0.0

    # Programme Structure facts for credits & ISA/MSE/ESE marks
    sf = snap.get("confirmed_structure_facts")
    if not isinstance(sf, dict) or not sf.get("course"):
        ds_ci = sec_by_doc.get(("detailed_syllabus", "course_info"))
        if isinstance(ds_ci, dict) and isinstance(ds_ci.get("confirmed_structure_facts"), dict):
            sf = ds_ci["confirmed_structure_facts"]
    sf = sf if isinstance(sf, dict) else {}
    sf_course = sf.get("course") if isinstance(sf.get("course"), dict) else {}
    sf_assess = sf.get("assessment") if isinstance(sf.get("assessment"), dict) else {}

    assess_components: List[Dict[str, Any]] = []
    for comp_key, comp_label in (("theory", "Theory"), ("practical", "Practical")):
        a = sf_assess.get(comp_key)
        if not isinstance(a, dict):
            continue
        isa = float(a.get("isa") or 0)
        mse = float(a.get("mse") or 0)
        ese = float(a.get("ese") or 0)
        tot = float(a.get("total") or (isa + mse + ese))
        if tot <= 0 and (isa + mse + ese) <= 0:
            continue
        denom = tot if tot > 0 else (isa + mse + ese)
        assess_components.append({
            "component": comp_label,
            "isa": isa,
            "mse": mse,
            "ese": ese,
            "total": denom,
            "isa_pct": round((isa / denom) * 100.0, 1) if denom > 0 else 0.0,
            "mse_pct": round((mse / denom) * 100.0, 1) if denom > 0 else 0.0,
            "ese_pct": round((ese / denom) * 100.0, 1) if denom > 0 else 0.0,
        })

    hours_weightage = {
        "modules": modules,
        "total_hours": total_hours or int(course.teaching_hours or 0),
        "credits": float(sf_course.get("credits") or course.credits or 0),
        "theory_hours": int(sf_course.get("theory_hours") or 0),
        "practical_hours": int(sf_course.get("practical_hours") or 0),
        "tutorial_hours": int(sf_course.get("tutorial_hours") or 0),
        "vertical": sf_course.get("vertical"),
        "assessment_components": assess_components,
    }
    return modules, hours_weightage


def _extract_resource_quality(course: Course, secs: List[AAPSection]) -> Dict[str, Any]:
    from app.services.assembly_service import build_context_from_db
    from app.services.export_service import get_missing_data_report

    snap = course.context_snapshot if isinstance(course.context_snapshot, dict) else {}
    sec_by_doc = {((s.document_type or "aap").strip() or "aap", s.section_key): s.content for s in secs}

    s4 = sec_by_doc.get(("aap", "section_4_resources"))
    if not isinstance(s4, dict):
        s4 = {}

    # Check cached file verification_cache_<course_id>.json + DB verification_audit
    va = sec_by_doc.get(("aap", "verification_audit"))
    cache_file = VERIFICATION_CACHE_DIR / f"verification_cache_{course.id}.json"
    cache_data: Dict[str, Any] = {}
    if cache_file.exists():
        try:
            loaded = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                cache_data = loaded
                if not va and isinstance(loaded.get("audit_trail"), list):
                    va = loaded["audit_trail"]
        except Exception:
            pass

    section_rows: List[Dict[str, Any]] = []
    tot_verified = 0
    tot_items = 0

    for code, key, label in SECTION_4_DEFS:
        items = s4.get(key)
        if not isinstance(items, list) or not items:
            items = cache_data.get(key) or snap.get(key) or []
        if not isinstance(items, list):
            items = []

        v_cnt = 0
        u_cnt = 0
        for item in items:
            if not isinstance(item, dict):
                u_cnt += 1
                continue
            if item.get("verified") is True:
                v_cnt += 1
            elif item.get("verified") is False:
                u_cnt += 1
            elif str(item.get("url") or "").startswith("http"):
                v_cnt += 1
            elif key in ("module_best_resources", "best_practices", "problem_statements"):
                # Deterministic structural/matrix tables without external URLs
                txt = str(item.get("best_paper") or item.get("statement") or item.get("item") or "").strip()
                if txt and txt != "--":
                    v_cnt += 1
                else:
                    u_cnt += 1
            else:
                u_cnt += 1

        tot_verified += v_cnt
        tot_items += len(items)
        section_rows.append({
            "section_code": code,
            "key": key,
            "label": label,
            "verified_count": v_cnt,
            "unverified_count": u_cnt,
            "total_count": len(items),
        })

    # Dropped / failed verification items from verification_audit trail
    dropped_items: List[Dict[str, Any]] = []
    if isinstance(va, list):
        seen_drop = set()
        for entry in va:
            if not isinstance(entry, dict):
                continue
            sec_c = str(entry.get("section") or "")
            if sec_c.startswith("10.A"):
                continue  # Section 10.A belongs to university benchmarks, keep focus on Section 4 dropped items
            status = entry.get("status")
            name_found = str(entry.get("name_found") or "").lower()
            is_bad = (status != 200) or (name_found == "no")
            if is_bad:
                ent = str(entry.get("entity") or entry.get("url") or "Unknown").strip()
                if (sec_c, ent) in seen_drop:
                    continue
                seen_drop.add((sec_c, ent))
                reason = (
                    "Filtered (unreliable domain / paywall)" if status == "filtered"
                    else f"HTTP {status}" if status not in (None, 200)
                    else "Entity title not confirmed on target page"
                )
                dropped_items.append({
                    "section_code": sec_c or "4",
                    "entity": ent[:120],
                    "url": str(entry.get("url") or ""),
                    "status": str(status) if status is not None else "no_response",
                    "reason": reason,
                })

    missing_fields: List[Dict[str, str]] = []
    try:
        ctx = build_context_from_db(course, secs, allow_external_network=False)
        rep = get_missing_data_report(ctx)
        missing_fields = rep.get("faculty_only_fields") or []
    except Exception:
        pass

    return {
        "sections": section_rows,
        "total_verified": tot_verified,
        "total_items": tot_items,
        "verified_pct": round((tot_verified / tot_items) * 100.0, 1) if tot_items > 0 else 0.0,
        "dropped_items": dropped_items[:40],
        "dropped_count": len(dropped_items),
        "missing_placeholder_fields": missing_fields[:25],
        "missing_placeholder_count": len(missing_fields),
    }


def _extract_review_progress(
    db: Session,
    course: Course,
    secs: List[AAPSection],
    revs: List[ReviewSubmission],
) -> Dict[str, Any]:
    from app.services.document_job_service import compute_canonical_section_counts

    counts = compute_canonical_section_counts(secs)
    doc_counts = [
        {"doc_type": dt, "label": info["label"], "approved": info["approved"], "total": info["total"]}
        for dt, info in counts["per_document_counts"].items()
    ]

    status_counter: Counter[str] = Counter()
    now_utc = datetime.now(timezone.utc)
    sub_rows: List[Dict[str, Any]] = []
    for r in revs:
        status_counter[r.status] += 1
        end_dt = r.decided_at or now_utc
        start_dt = r.submitted_at
        if start_dt and start_dt.tzinfo is None:
            start_dt = start_dt.replace(tzinfo=timezone.utc)
        if end_dt and end_dt.tzinfo is None:
            end_dt = end_dt.replace(tzinfo=timezone.utc)
        hrs = round(max(0.0, (end_dt - start_dt).total_seconds() / 3600.0), 1) if start_dt else 0.0
        sub_rows.append({
            "id": str(r.id),
            "document_type": r.document_type,
            "document_label": r.document_type.replace("_", " ").title(),
            "version_no": int(r.version_no or 1),
            "status": r.status,
            "rating": r.rating,
            "submitted_at": r.submitted_at.isoformat() if r.submitted_at else None,
            "decided_at": r.decided_at.isoformat() if r.decided_at else None,
            "hours_in_status": hrs,
        })

    comments = (
        db.query(ReviewComment)
        .filter(ReviewComment.submission_id.in_([r.id for r in revs]))
        .all()
        if revs else []
    )
    heat_map: Dict[str, Dict[str, int]] = {}
    open_comments = 0
    resolved_comments = 0
    for cm in comments:
        sk = str(cm.section_key or "general")
        slot = heat_map.setdefault(sk, {"total": 0, "open": 0, "resolved": 0, "required_changes": 0})
        slot["total"] += 1
        if cm.resolved:
            slot["resolved"] += 1
            resolved_comments += 1
        else:
            slot["open"] += 1
            open_comments += 1
        if cm.kind == "required_change":
            slot["required_changes"] += 1

    heat_strip = [
        {
            "section_key": sk,
            "total_comments": d["total"],
            "open_comments": d["open"],
            "resolved_comments": d["resolved"],
            "required_changes": d["required_changes"],
        }
        for sk, d in sorted(heat_map.items(), key=lambda kv: (-kv[1]["open"], -kv[1]["total"], kv[0]))
    ]

    return {
        "submissions": sub_rows,
        "status_summary": [{"status": k, "count": v} for k, v in status_counter.items()],
        "comment_heat_strip": heat_strip,
        "section_approval_by_doc": doc_counts,
        "approved_sections": counts["approved_sections_count"],
        "total_sections": counts["total_sections_count"],
        "open_comments": open_comments,
        "resolved_comments": resolved_comments,
        "total_comments": open_comments + resolved_comments,
    }


def _extract_assignment_analytics(db: Session, batches: List[AssignmentBatch]) -> Dict[str, Any]:
    out_batches: List[Dict[str, Any]] = []
    for b in batches:
        divs = (
            db.query(AssignmentDivision)
            .filter(AssignmentDivision.batch_id == b.id)
            .order_by(AssignmentDivision.division_index)
            .all()
        )
        items = db.query(AssignmentItem).filter(AssignmentItem.batch_id == b.id).all()

        dim_counters: Dict[str, Counter[str]] = {}
        word_counts: List[int] = []
        tier_counter: Counter[str] = Counter()

        for it in items:
            if it.difficulty_tier is not None:
                tier_key = f"Tier {round(float(it.difficulty_tier))}"
                tier_counter[tier_key] += 1
            tjson = it.tuple_json if isinstance(it.tuple_json, dict) else {}
            for dk, dv in tjson.items():
                val_str = str(dv or "").strip()
                if val_str:
                    dim_counters.setdefault(str(dk), Counter())[val_str] += 1
            if isinstance(it.content_json, dict) and it.content_json:
                words = len(re.findall(r"\b\w+\b", json.dumps(it.content_json)))
                word_counts.append(words)

        dimensions = []
        for d_name, cnt in dim_counters.items():
            vals = [{"value": v, "count": c} for v, c in cnt.most_common(12)]
            dimensions.append({"name": d_name, "unique_count": len(cnt), "values": vals})

        # Word count histogram buckets
        word_hist: List[Dict[str, Any]] = []
        if word_counts:
            mn, mx = min(word_counts), max(word_counts)
            step = max(50, ((mx - mn) // 5) or 100)
            buckets: Dict[str, int] = {}
            for w in word_counts:
                b_start = ((w - mn) // step) * step + mn
                lbl = f"{b_start}-{b_start + step - 1}w"
                buckets[lbl] = buckets.get(lbl, 0) + 1
            word_hist = [{"bucket": k, "count": v} for k, v in buckets.items()]

        tier_hist = [{"tier": k, "count": v} for k, v in sorted(tier_counter.items())]
        vr = b.validation_report if isinstance(b.validation_report, dict) else {}
        summary = vr.get("summary") if isinstance(vr.get("summary"), dict) else {}

        out_batches.append({
            "id": str(b.id),
            "title": b.title,
            "assignment_type": b.assignment_type or "Written",
            "status": b.status,
            "total_students": int(b.total_students or 0),
            "total_marks": int(b.total_marks or 0),
            "overall_ready": bool(vr.get("overall_ready", False)),
            "avg_neighbor_diff": summary.get("avg_neighbor_diff"),
            "min_neighbor_diff": summary.get("min_neighbor_diff"),
            "worst_tier_deviation": summary.get("worst_tier_deviation"),
            "passed_hard": summary.get("passed_hard"),
            "failed_hard": summary.get("failed_hard"),
            "divisions": [{"name": d.division_name, "count": d.student_count} for d in divs],
            "dimensions": dimensions,
            "word_histogram": word_hist,
            "tier_histogram": tier_hist,
            "validation_checks": [
                {
                    "name": c.get("name", ""),
                    "severity": c.get("severity", "hard"),
                    "status": c.get("status", "pass"),
                    "message": c.get("message", ""),
                }
                for c in (vr.get("checks") or [])
                if isinstance(c, dict)
            ],
        })
    return {"batches": out_batches}


def _compute_headline_insights(
    selected_course: Dict[str, Any],
    health: Dict[str, Any],
    co_map: Dict[str, Any],
    bloom: Dict[str, Any],
    hw: Dict[str, Any],
    cov: Dict[str, Any],
    res_q: Dict[str, Any],
    rev: Dict[str, Any],
    assign: Dict[str, Any],
    multi: List[Dict[str, Any]],
) -> Dict[str, str]:
    code = selected_course.get("course_code") or "Course"

    # Bloom headline
    tva = bloom["target_vs_actual"]
    top_levels = sorted(tva, key=lambda r: -r["actual_pct"])
    gaps = bloom["gaps"]
    if tva and any(r["actual_pct"] > 0 for r in tva):
        top2 = [r for r in top_levels if r["actual_pct"] > 0][:2]
        top_sum = round(sum(r["actual_pct"] for r in top2), 1)
        top_names = "/".join(r["level"] for r in top2)
        gap_txt = f"nothing assesses {' or '.join(gaps)}." if gaps else "all 6 cognitive levels are represented."
        bloom_hl = f"{top_sum:g}% of assessed marks sit at {top_names}; {gap_txt}"
    else:
        co_total = sum(r["co_count"] for r in tva)
        bloom_hl = (
            f"{co_total} COs span {health['bloom_coverage']['active_levels']}/6 Bloom levels; generate a Question Paper for actual mark spread."
            if co_total > 0
            else "No Bloom levels recorded yet for this course."
        )

    # CO-PO headline
    n_los = co_map["total_los"]
    n_cos = len(co_map["co_keys"])
    if n_los > 0:
        co_hl = f"{health['co_coverage']['mapped_cos']} of {n_cos} COs map across {n_los} Learning Outcomes into NBA POs/PSOs."
    else:
        co_hl = f"No computed CO->LO->PO mapping chain found yet for {code}."

    # Hours & Weightage headline
    mods = hw["modules"]
    if mods:
        max_m = max(mods, key=lambda m: m["hours"])
        hours_hl = f"{len(mods)} modules total {hw['total_hours']} hrs ({hw['credits']:g} credits); Module {max_m['module_no']} carries the highest weight ({max_m['hours']} hrs)."
    else:
        hours_hl = "No module hours structured yet."

    # Coverage Matrix & Sankey
    if cov["has_qp"]:
        gap_cnt = len(cov["empty_gaps"])
        cov_hl = (
            f"{gap_cnt} mapped Module×CO pair{'s have' if gap_cnt != 1 else ' has'} 0 exam marks."
            if gap_cnt > 0
            else "All mapped Module×CO pairs are represented in the Question Paper."
        )
    else:
        cov_hl = "No approved Question Paper yet — matrix shows mapped curriculum links only."

    # Resource quality
    if res_q["total_items"] > 0:
        res_hl = f"{res_q['total_verified']} of {res_q['total_items']} Section 4 resources verified ({res_q['verified_pct']:g}%), with {res_q['dropped_count']} flagged/dropped links."
    else:
        res_hl = "No AAP Section 4 resources recorded yet for this course."

    # Review progress
    if rev["submissions"]:
        rev_hl = f"{len(rev['submissions'])} review submission(s) tracked; {rev['open_comments']} open mentor comment(s)."
    else:
        rev_hl = f"{rev['approved_sections']} of {rev['total_sections']} internal sections approved; not yet submitted for Mentor Review."

    # Assignment analytics
    if assign["batches"]:
        tot_stu = sum(b["total_students"] for b in assign["batches"])
        assign_hl = f"{len(assign['batches'])} batch(es) across {tot_stu} students with balanced personalised tuples."
    else:
        assign_hl = "No personalised assignment batches generated for this course yet."

    # Multi-course
    if len(multi) >= 2:
        top_c = max(multi, key=lambda c: c["health_score"])
        multi_hl = f"Comparing {len(multi)} courses; {top_c['course_code']} leads overall readiness at {top_c['health_score']}%."
    else:
        multi_hl = "Add 2 or more courses to compare readiness across your portfolio."

    return {
        "health": f"{code} overall readiness: {health['documents_approved']['pct']:g}% sections approved, {health['co_coverage']['pct']:g}% CO coverage.",
        "co_po": co_hl,
        "bloom": bloom_hl,
        "hours": hours_hl,
        "coverage": cov_hl,
        "resources": res_hl,
        "review": rev_hl,
        "assignments": assign_hl,
        "comparison": multi_hl,
    }


def _get_bulk_course_summaries(
    db: Session,
    *,
    user_id: Any,
    scope: str,
    semester: Optional[str],
    courses: List[Course],
) -> List[Dict[str, Any]]:
    """
    Fast batched summary across accessible courses using only stored artifacts
    (no SentenceTransformer / compute_mappings / network work on unviewed courses),
    cached by multi-course fingerprint.
    """
    from app.services.document_job_service import compute_canonical_section_counts

    target_courses = courses[:20]
    if not target_courses:
        return []
    cids = [c.id for c in target_courses]

    sec_agg = dict(
        db.query(AAPSection.course_id, func.max(AAPSection.updated_at))
        .filter(AAPSection.course_id.in_(cids))
        .group_by(AAPSection.course_id)
        .all()
    )
    qp_agg = dict(
        db.query(QuestionPaper.course_id, func.count(QuestionPaper.id))
        .filter(QuestionPaper.course_id.in_(cids))
        .group_by(QuestionPaper.course_id)
        .all()
    )
    bat_agg = dict(
        db.query(AssignmentBatch.course_id, func.count(AssignmentBatch.id))
        .filter(AssignmentBatch.course_id.in_(cids))
        .group_by(AssignmentBatch.course_id)
        .all()
    )
    rev_agg = dict(
        db.query(ReviewSubmission.course_id, func.count(ReviewSubmission.id))
        .filter(ReviewSubmission.course_id.in_(cids), ReviewSubmission.status != "withdrawn")
        .group_by(ReviewSubmission.course_id)
        .all()
    )
    sum_fp = hashlib.sha256(
        "|".join(
            f"{c.id}:{c.updated_at}:{sec_agg.get(c.id)}:{qp_agg.get(c.id, 0)}:{bat_agg.get(c.id, 0)}:{rev_agg.get(c.id, 0)}"
            for c in target_courses
        ).encode("utf-8")
    ).hexdigest()[:24]
    sum_cache_key = f"sum|{user_id}|{scope}|{semester or 'all'}|{sum_fp}"

    with _CACHE_LOCK:
        cached = _SUMMARIES_CACHE.get(sum_cache_key)
        if cached is not None:
            _SUMMARIES_CACHE.move_to_end(sum_cache_key)
            return list(cached)

    # Batch-fetch only required tables across all target_courses in 4 queries
    all_secs = db.query(AAPSection).filter(AAPSection.course_id.in_(cids)).all()
    all_qps = db.query(QuestionPaper).filter(QuestionPaper.course_id.in_(cids)).all()
    all_revs = (
        db.query(ReviewSubmission)
        .filter(ReviewSubmission.course_id.in_(cids), ReviewSubmission.status != "withdrawn")
        .all()
    )
    rev_ids = [r.id for r in all_revs]
    open_cm_by_rev: Dict[Any, int] = {}
    if rev_ids:
        for sid, cnt in (
            db.query(ReviewComment.submission_id, func.count(ReviewComment.id))
            .filter(ReviewComment.submission_id.in_(rev_ids), ReviewComment.resolved == False)  # noqa: E712
            .group_by(ReviewComment.submission_id)
            .all()
        ):
            open_cm_by_rev[sid] = int(cnt or 0)

    secs_by_c: Dict[Any, List[AAPSection]] = {cid: [] for cid in cids}
    for s in all_secs:
        secs_by_c.setdefault(s.course_id, []).append(s)

    qps_by_c: Dict[Any, List[QuestionPaper]] = {cid: [] for cid in cids}
    for q in all_qps:
        qps_by_c.setdefault(q.course_id, []).append(q)

    revs_by_c: Dict[Any, List[ReviewSubmission]] = {cid: [] for cid in cids}
    for r in all_revs:
        revs_by_c.setdefault(r.course_id, []).append(r)

    summaries: List[Dict[str, Any]] = []
    for c in target_courses:
        secs = secs_by_c.get(c.id, [])
        qps = qps_by_c.get(c.id, [])
        revs = revs_by_c.get(c.id, [])
        snap = c.context_snapshot if isinstance(c.context_snapshot, dict) else {}
        sec_by_doc = {((s.document_type or "aap").strip() or "aap", s.section_key): s.content for s in secs}

        # Lightweight mapping stats from stored derived_mappings or aap.co_po_mapping
        dm = snap.get("derived_mappings") if isinstance(snap.get("derived_mappings"), dict) else {}
        co_po = dm.get("co_po") if isinstance(dm.get("co_po"), dict) else {}
        if not co_po:
            raw_copo = sec_by_doc.get(("aap", "co_po_mapping")) or snap.get("co_po_mapping")
            if isinstance(raw_copo, list):
                co_po = {
                    str(row.get("co_id") or row.get("co")): (row.get("mappings") if isinstance(row.get("mappings"), dict) else {})
                    for row in raw_copo
                    if isinstance(row, dict) and (row.get("co_id") or row.get("co"))
                }
        co_defs = sec_by_doc.get(("aap", "course_outcomes")) or snap.get("course_outcomes") or []
        co_keys = dm.get("co_keys") if isinstance(dm.get("co_keys"), list) and dm.get("co_keys") else list(co_po.keys())
        if not co_keys and isinstance(co_defs, list):
            co_keys = [
                str(co.get("co_id") or co.get("co_code") or f"CO{i+1}")
                if isinstance(co, dict) else f"CO{i+1}"
                for i, co in enumerate(co_defs)
            ]
        mapped_cos = sum(
            1 for ck in co_keys
            if isinstance(co_po.get(ck), dict) and any(_parse_nn_cell(v)[0] > 0 for v in co_po[ck].values())
        )
        total_los = int(dm.get("total_los") or 0)
        n_cos = max(1, len(co_keys))
        co_cov_pct = round((mapped_cos / n_cos) * 100.0, 1) if co_keys else 0.0

        # Lightweight hours/credits
        sf = snap.get("confirmed_structure_facts") if isinstance(snap.get("confirmed_structure_facts"), dict) else {}
        sf_course = sf.get("course") if isinstance(sf.get("course"), dict) else {}
        raw_mods = snap.get("canonical_modules") or snap.get("modules") or []
        total_hours = sum(int(m.get("hours") or 0) for m in raw_mods if isinstance(m, dict)) or int(c.teaching_hours or 0)
        credits = float(sf_course.get("credits") or c.credits or 0)

        # Lightweight resource verification count
        s4 = sec_by_doc.get(("aap", "section_4_resources"))
        s4 = s4 if isinstance(s4, dict) else {}
        tot_v = 0
        tot_i = 0
        for _, key, _ in SECTION_4_DEFS:
            items = s4.get(key) or snap.get(key) or []
            if not isinstance(items, list):
                continue
            for item in items:
                tot_i += 1
                if isinstance(item, dict) and (
                    item.get("verified") is True
                    or (item.get("verified") is not False and str(item.get("url") or "").startswith("http"))
                    or (key in ("module_best_resources", "best_practices", "problem_statements") and str(item.get("best_paper") or item.get("statement") or item.get("item") or "").strip() not in ("", "--"))
                ):
                    tot_v += 1
        res_pct = round((tot_v / tot_i) * 100.0, 1) if tot_i > 0 else 0.0

        # Lightweight approval + comments
        counts = compute_canonical_section_counts(secs)
        app_pct = round((counts["approved_sections_count"] / max(1, counts["total_sections_count"])) * 100.0, 1)
        open_comments = sum(open_cm_by_rev.get(r.id, 0) for r in revs)

        # Lightweight Bloom level count from QPs / COs
        active_blooms_set = set()
        for co in (co_defs if isinstance(co_defs, list) else []):
            if isinstance(co, dict):
                bl = _norm_bloom(co.get("blooms_level") or co.get("bloom_level"))
                if bl:
                    active_blooms_set.add(bl)
        for qp in qps:
            if isinstance(qp.questions, list):
                for q in qp.questions:
                    if isinstance(q, dict):
                        bl = _norm_bloom(q.get("blooms_level") or q.get("bloom_level"))
                        if bl:
                            active_blooms_set.add(bl)

        health_score = round((co_cov_pct * 0.30) + (res_pct * 0.30) + (app_pct * 0.40), 1)
        summaries.append({
            "id": str(c.id),
            "course_code": c.course_code or "COURSE",
            "course_name": c.course_name or "Untitled Course",
            "semester": str(c.semester or "—"),
            "credits": credits,
            "total_hours": total_hours,
            "has_mappings": bool(total_los > 0 or co_po),
            "has_qp": any(bool(qp.questions) for qp in qps),
            "has_audit": any(s.document_type == "audit" for s in secs),
            "has_batches": (bat_agg.get(c.id, 0) or 0) > 0,
            "has_reviews": len(revs) > 0,
            "co_coverage_pct": co_cov_pct,
            "bloom_levels_count": len(active_blooms_set),
            "verified_resources_pct": res_pct,
            "approved_sections_pct": app_pct,
            "open_comments": open_comments,
            "batch_count": int(bat_agg.get(c.id, 0) or 0),
            "health_score": health_score,
        })

    with _CACHE_LOCK:
        _SUMMARIES_CACHE[sum_cache_key] = summaries
        if len(_SUMMARIES_CACHE) > _MAX_CACHE_ENTRIES:
            _SUMMARIES_CACHE.popitem(last=False)

    return list(summaries)


def get_analytics_workspace(
    db: Session,
    *,
    user: User,
    course_id: Optional[str] = None,
    semester: Optional[str] = None,
    doc_type: str = "all",
    scope: str = "faculty",
) -> Dict[str, Any]:
    """
    Build the full read-only Analytics Workspace payload for an authenticated user.
    Caches by DB content fingerprint for instant repeat switching.
    """
    t0 = time.perf_counter()
    accessible = _resolve_accessible_courses(db, user, scope=scope, course_id=course_id, semester=semester)

    if not accessible:
        return {
            "empty": True,
            "scope": scope,
            "courses": [],
            "semesters": [],
            "selected_course": None,
            "filters": {"course_id": course_id, "semester": semester or "all", "doc_type": doc_type or "all"},
            "cached": False,
            "timing_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    # Select target course: explicit course_id OR richest course using grouped SQL counts
    selected: Optional[Course] = None
    if course_id:
        selected = next((c for c in accessible if str(c.id) == str(course_id)), None)
    if selected is None:
        cids_all = [c.id for c in accessible]
        sec_cnts = dict(
            db.query(AAPSection.course_id, func.count(AAPSection.id))
            .filter(AAPSection.course_id.in_(cids_all))
            .group_by(AAPSection.course_id)
            .all()
        )
        qp_cnts = dict(
            db.query(QuestionPaper.course_id, func.count(QuestionPaper.id))
            .filter(QuestionPaper.course_id.in_(cids_all))
            .group_by(QuestionPaper.course_id)
            .all()
        )

        def _rank_key(c: Course) -> Tuple[int, int, str]:
            snap = c.context_snapshot if isinstance(c.context_snapshot, dict) else {}
            has_dm = 1 if snap.get("derived_mappings") else 0
            return (has_dm + (1 if qp_cnts.get(c.id, 0) else 0), int(sec_cnts.get(c.id, 0) or 0), str(c.updated_at or c.created_at or ""))

        selected = max(accessible, key=_rank_key)

    fp = _course_fingerprint(db, accessible, str(selected.id))
    cache_key = f"{user.id}|{scope}|{selected.id}|{semester or 'all'}|{doc_type or 'all'}|{fp}"

    with _CACHE_LOCK:
        hit = _WORKSPACE_CACHE.get(cache_key)
        if hit is not None:
            _WORKSPACE_CACHE.move_to_end(cache_key)
            res_copy = dict(hit)
            res_copy["cached"] = True
            res_copy["timing_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
            return res_copy

    all_summaries = _get_bulk_course_summaries(
        db, user_id=user.id, scope=scope, semester=semester, courses=accessible
    )
    semesters = sorted({str(c.semester or "").strip() for c in accessible if str(c.semester or "").strip()})

    bundle = _load_course_bundle(db, selected)
    secs, qps, batches, revs = bundle["secs"], bundle["qps"], bundle["batches"], bundle["revs"]

    co_map = _extract_mappings_source_of_truth(selected, secs)
    modules, hw = _extract_hours_and_weightage(selected, secs, co_map)
    bloom, cov = _extract_bloom_and_coverage(selected, secs, qps, batches, co_map, modules)
    res_q = _extract_resource_quality(selected, secs)
    rev = _extract_review_progress(db, selected, secs, revs)
    assign = _extract_assignment_analytics(db, batches)

    n_cos = max(1, len(co_map["co_keys"]))
    co_cov_pct = round((co_map["mapped_cos_count"] / n_cos) * 100.0, 1) if co_map["co_keys"] else 0.0
    active_bloom_levels = sum(1 for r in bloom["target_vs_actual"] if r["actual_marks"] > 0 or r["co_count"] > 0)
    bloom_cov_pct = round((active_bloom_levels / 6.0) * 100.0, 1)
    app_pct = round((rev["approved_sections"] / max(1, rev["total_sections"])) * 100.0, 1)

    health_strip = {
        "co_coverage": {
            "mapped_cos": co_map["mapped_cos_count"],
            "total_cos": len(co_map["co_keys"]),
            "pct": co_cov_pct,
            "total_lo_pi_links": co_map["total_los"],
            "sparkline": [max(0, sum(c["n"] for c in co_map["po_cells"] if c["co"] == ck)) for ck in co_map["co_keys"]],
        },
        "bloom_coverage": {
            "active_levels": active_bloom_levels,
            "total_levels": 6,
            "hots_pct": bloom["hots_pct"],
            "pct": bloom_cov_pct,
            "sparkline": [int(r["actual_pct"] or r["co_count"] * 15) for r in bloom["target_vs_actual"]],
        },
        "verified_resources": {
            "verified_count": res_q["total_verified"],
            "total_count": res_q["total_items"],
            "pct": res_q["verified_pct"],
            "dropped_count": res_q["dropped_count"],
            "sparkline": [s["verified_count"] for s in res_q["sections"][:8]],
        },
        "documents_approved": {
            "approved_sections": rev["approved_sections"],
            "total_sections": rev["total_sections"],
            "pct": app_pct,
            "docs_fully_approved": sum(1 for d in rev["section_approval_by_doc"] if d["total"] > 0 and d["approved"] >= d["total"]),
            "total_docs": len(rev["section_approval_by_doc"]),
            "sparkline": [round((d["approved"] / max(1, d["total"])) * 100) for d in rev["section_approval_by_doc"]],
        },
        "review_comments": {
            "open_count": rev["open_comments"],
            "resolved_count": rev["resolved_comments"],
            "total_count": rev["total_comments"],
            "sparkline": [h["open_comments"] for h in rev["comment_heat_strip"][:8]] or [0],
        },
    }

    selected_summary = {
        "id": str(selected.id),
        "course_code": selected.course_code or "COURSE",
        "course_name": selected.course_name or "Untitled Course",
        "semester": str(selected.semester or "—"),
        "program": selected.program or "",
        "department": selected.department or "",
        "credits": hw["credits"],
        "theory_hours": hw["theory_hours"],
        "practical_hours": hw["practical_hours"],
        "tutorial_hours": hw["tutorial_hours"],
        "vertical": hw["vertical"],
    }

    insights = _compute_headline_insights(
        selected_summary, health_strip, co_map, bloom, hw, cov, res_q, rev, assign, all_summaries
    )

    payload: Dict[str, Any] = {
        "empty": False,
        "scope": scope,
        "courses": all_summaries,
        "semesters": semesters,
        "selected_course": selected_summary,
        "filters": {
            "course_id": str(selected.id),
            "semester": semester or "all",
            "doc_type": doc_type or "all",
        },
        "health_strip": health_strip,
        "co_po_matrix": co_map,
        "bloom_analytics": bloom,
        "hours_and_weightage": hw,
        "assessment_coverage": cov,
        "resource_quality": res_q,
        "review_progress": rev,
        "assignment_analytics": assign,
        "multi_course_comparison": all_summaries,
        "insights": insights,
        "cached": False,
        "content_hash": fp,
        "timing_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }

    with _CACHE_LOCK:
        _WORKSPACE_CACHE[cache_key] = payload
        if len(_WORKSPACE_CACHE) > _MAX_CACHE_ENTRIES:
            _WORKSPACE_CACHE.popitem(last=False)

    return payload
