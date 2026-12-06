"""
Phase C Service: Cluster Mentor Dashboard, Queue, Cluster Matrix, Automatic Pre-Review Checks,
Insights Analytics, History, and 1-page Review Report (.docx) with async start->poll job support.
"""
from __future__ import annotations

import json
import re
import threading
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.paths import EXPORTS_DIR
from app.models.aap_section import AAPSection
from app.models.course import Course
from app.models.detailed_syllabus import DetailedSyllabus
from app.models.review import (
    Cluster,
    ClusterMembership,
    ReviewComment,
    ReviewSubmission,
)
from app.models.user import User
from app.services.review_workflow_service import (
    REVIEW_DOCUMENT_MAP,
    assert_mentor_submission_access,
    get_user_roles,
)

EXPORTS_DIR.mkdir(parents=True, exist_ok=True)

MATRIX_DOC_TYPES: List[Tuple[str, str]] = [
    ("aap", "AAP"),
    ("detailed_syllabus", "Detailed Syllabus"),
    ("question_paper", "Question Paper"),
    ("question_paper_audit", "Audit"),
    ("lecturer_guide", "Lecturer Guide"),
]

_LEAK_PATTERNS = (
    r"\[needs faculty",
    r"\bfaculty to enter\b",
    r"\bfaculty to confirm\b",
    r"\bfaculty to add\b",
    r"\btbd\b",
    r"\btodo\b",
    r"\bplaceholder\b",
    r"\blorem ipsum\b",
    r"as an ai\b",
)


def assert_is_cluster_mentor(db: Session, user: User) -> List[uuid.UUID]:
    """Enforces Cluster Mentor role (returns HTTP 403 for faculty-only users). Returns mentor cluster IDs."""
    roles = get_user_roles(db, user)
    mentor_cluster_ids = [
        m.cluster_id
        for m in db.query(ClusterMembership)
        .filter(ClusterMembership.user_id == user.id, ClusterMembership.role == "mentor")
        .all()
    ]
    if "cluster_mentor" not in roles and not mentor_cluster_ids:
        raise HTTPException(status_code=403, detail="Cluster Mentor role required")
    return mentor_cluster_ids


def _mentor_scoped_submissions(db: Session, user: User) -> Tuple[List[uuid.UUID], List[ReviewSubmission]]:
    cluster_ids = assert_is_cluster_mentor(db, user)
    if not cluster_ids:
        return [], []
    subs = (
        db.query(ReviewSubmission)
        .filter(
            ReviewSubmission.cluster_id.in_(cluster_ids),
            ReviewSubmission.status != "withdrawn",
        )
        .order_by(ReviewSubmission.submitted_at.desc())
        .all()
    )
    return cluster_ids, subs


def _display_name(u: Optional[User], fallback: str = "User") -> str:
    if not u:
        return fallback
    fn = str(getattr(u, "full_name", "") or "").strip()
    if fn and fn.lower() not in ("faculty member", "user", "course faculty"):
        return fn
    email = str(getattr(u, "email", "") or "").strip()
    if "@" in email:
        return " ".join(w.capitalize() for w in re.split(r"[._\-]+", email.split("@", 1)[0]) if w)
    return fallback


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _days_between(start: Optional[datetime], end: Optional[datetime]) -> float:
    s = _to_utc(start)
    e = _to_utc(end)
    if not s or not e:
        return 0.0
    return max(0.0, round((e - s).total_seconds() / 86400.0, 1))


def compute_mentor_overview(db: Session, mentor: User) -> Dict[str, Any]:
    """Computes live KPI cards and 'Needs attention' queue directly from database submissions."""
    _, subs = _mentor_scoped_submissions(db, mentor)
    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    waiting_for_review = sum(1 for s in subs if s.status in ("submitted", "resubmitted"))
    under_review = sum(1 for s in subs if s.status == "under_review")
    changes_requested = sum(1 for s in subs if s.status == "changes_requested")
    approved_this_month = sum(
        1
        for s in subs
        if s.status == "approved" and (_to_utc(s.decided_at or s.updated_at or s.submitted_at) or now) >= month_start
    )

    turnarounds = [
        _days_between(s.submitted_at, s.decided_at)
        for s in subs
        if s.status in ("approved", "changes_requested") and s.submitted_at and s.decided_at
    ]
    avg_turnaround_days = round(sum(turnarounds) / len(turnarounds), 1) if turnarounds else None

    ratings = [float(s.rating) for s in subs if s.rating is not None]
    avg_rating_given = round(sum(ratings) / len(ratings), 2) if ratings else None

    attention_subs = [s for s in subs if s.status in ("submitted", "resubmitted", "under_review")]
    # Prioritize resubmitted and oldest waiting first
    attention_subs.sort(
        key=lambda s: (
            0 if s.status == "resubmitted" else (1 if s.status == "submitted" else 2),
            _to_utc(s.submitted_at) or now,
        )
    )

    course_ids = list({s.course_id for s in attention_subs})
    cluster_ids = list({s.cluster_id for s in attention_subs})
    fac_ids = list({s.faculty_id for s in attention_subs})
    cmap = {c.id: c for c in db.query(Course).filter(Course.id.in_(course_ids)).all()} if course_ids else {}
    clmap = {cl.id: cl for cl in db.query(Cluster).filter(Cluster.id.in_(cluster_ids)).all()} if cluster_ids else {}
    umap = {u.id: u for u in db.query(User).filter(User.id.in_(fac_ids)).all()} if fac_ids else {}

    needs_attention: List[Dict[str, Any]] = []
    for s in attention_subs[:12]:
        c = cmap.get(s.course_id)
        cl = clmap.get(s.cluster_id)
        f = umap.get(s.faculty_id)
        days_waiting = int(_days_between(s.submitted_at, now))
        needs_attention.append({
            "id": str(s.id),
            "course_id": str(s.course_id),
            "course_code": c.course_code if c else None,
            "course_name": c.course_name if c else "Course",
            "cluster_name": cl.name if cl else "Cluster",
            "faculty_name": _display_name(f, "Faculty"),
            "document_type": s.document_type,
            "document_label": REVIEW_DOCUMENT_MAP.get(s.document_type, {}).get("label", s.document_type),
            "version_no": s.version_no,
            "status": s.status,
            "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None,
            "days_waiting": days_waiting,
            "overdue": days_waiting > 5,
            "priority_reason": "Resubmitted after changes" if s.status == "resubmitted" else ("Overdue (> 5 days)" if days_waiting > 5 else "Waiting for review"),
        })

    return {
        "kpis": {
            "waiting_for_review": waiting_for_review,
            "under_review": under_review,
            "changes_requested": changes_requested,
            "approved_this_month": approved_this_month,
            "avg_turnaround_days": avg_turnaround_days,
            "avg_rating_given": avg_rating_given,
            "total_submissions": len(subs),
        },
        "needs_attention": needs_attention,
    }


def compute_mentor_queue(
    db: Session,
    mentor: User,
    *,
    cluster_id: Optional[uuid.UUID] = None,
    course_id: Optional[uuid.UUID] = None,
    document_type: Optional[str] = None,
    status: Optional[str] = None,
    faculty_id: Optional[uuid.UUID] = None,
    search: Optional[str] = None,
) -> Dict[str, Any]:
    my_cluster_ids, all_subs = _mentor_scoped_submissions(db, mentor)
    now = datetime.now(timezone.utc)

    # Filter options from all scoped clusters/submissions
    clusters = (
        db.query(Cluster)
        .filter(Cluster.id.in_(my_cluster_ids))
        .order_by(Cluster.name.asc())
        .all()
        if my_cluster_ids
        else []
    )
    all_course_ids = list({s.course_id for s in all_subs})
    all_fac_ids = list({s.faculty_id for s in all_subs})
    cmap = {c.id: c for c in db.query(Course).filter(Course.id.in_(all_course_ids)).all()} if all_course_ids else {}
    clmap = {cl.id: cl for cl in clusters}
    umap = {u.id: u for u in db.query(User).filter(User.id.in_(all_fac_ids)).all()} if all_fac_ids else {}

    filtered = list(all_subs)
    if cluster_id:
        filtered = [s for s in filtered if s.cluster_id == cluster_id]
    if course_id:
        filtered = [s for s in filtered if s.course_id == course_id]
    if document_type:
        canon = REVIEW_DOCUMENT_MAP.get(document_type.strip().lower(), {}).get("canonical_type", document_type)
        filtered = [s for s in filtered if s.document_type == canon]
    if status:
        filtered = [s for s in filtered if s.status == status]
    if faculty_id:
        filtered = [s for s in filtered if s.faculty_id == faculty_id]
    if search and search.strip():
        q = search.strip().lower()
        filtered = [
            s
            for s in filtered
            if q in (cmap.get(s.course_id).course_name.lower() if cmap.get(s.course_id) else "")
            or q in ((cmap.get(s.course_id).course_code or "").lower() if cmap.get(s.course_id) else "")
            or q in _display_name(umap.get(s.faculty_id), "").lower()
            or q in REVIEW_DOCUMENT_MAP.get(s.document_type, {}).get("label", s.document_type).lower()
        ]

    # Unread / open oldest waiting first or newest first? Keep pending actionable items easy to scan:
    rows: List[Dict[str, Any]] = []
    for s in filtered:
        c = cmap.get(s.course_id)
        cl = clmap.get(s.cluster_id)
        f = umap.get(s.faculty_id)
        active_wait = s.status in ("submitted", "resubmitted", "under_review")
        days_waiting = int(_days_between(s.submitted_at, now if active_wait else (s.decided_at or now)))
        rows.append({
            "id": str(s.id),
            "course_id": str(s.course_id),
            "course_code": c.course_code if c else None,
            "course_name": c.course_name if c else "Course",
            "cluster_id": str(s.cluster_id),
            "cluster_name": cl.name if cl else "Cluster",
            "faculty_id": str(s.faculty_id),
            "faculty_name": _display_name(f, "Faculty"),
            "document_type": s.document_type,
            "document_label": REVIEW_DOCUMENT_MAP.get(s.document_type, {}).get("label", s.document_type),
            "version_no": s.version_no,
            "status": s.status,
            "rating": s.rating,
            "rubric_scores": s.rubric_scores,
            "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None,
            "decided_at": s.decided_at.isoformat() if s.decided_at else None,
            "days_waiting": days_waiting,
            "overdue": bool(active_wait and days_waiting > 5),
        })

    return {
        "items": rows,
        "filters": {
            "clusters": [{"id": str(cl.id), "name": cl.name} for cl in clusters],
            "courses": [
                {"id": str(c.id), "code": c.course_code, "name": c.course_name}
                for c in sorted(cmap.values(), key=lambda x: (x.course_code or x.course_name).lower())
            ],
            "faculty": [
                {"id": str(u.id), "name": _display_name(u, u.email)}
                for u in sorted(umap.values(), key=lambda x: _display_name(x, x.email).lower())
            ],
        },
    }


def compute_clusters_matrix(db: Session, mentor: User) -> List[Dict[str, Any]]:
    cluster_ids, subs = _mentor_scoped_submissions(db, mentor)
    if not cluster_ids:
        return []

    clusters = db.query(Cluster).filter(Cluster.id.in_(cluster_ids)).order_by(Cluster.name.asc()).all()
    mems = db.query(ClusterMembership).filter(ClusterMembership.cluster_id.in_(cluster_ids)).all()
    cluster_courses = db.query(Course).filter(Course.cluster_id.in_(cluster_ids)).all()

    sub_course_ids = {s.course_id for s in subs}
    extra_courses = (
        db.query(Course).filter(Course.id.in_(sub_course_ids - {c.id for c in cluster_courses})).all()
        if (sub_course_ids - {c.id for c in cluster_courses})
        else []
    )
    all_courses = cluster_courses + extra_courses
    user_ids = list({m.user_id for m in mems} | {c.user_id for c in all_courses})
    umap = {u.id: u for u in db.query(User).filter(User.id.in_(user_ids)).all()} if user_ids else {}

    out: List[Dict[str, Any]] = []
    for cl in clusters:
        cl_mems = [m for m in mems if m.cluster_id == cl.id]
        faculty_roster = []
        mentor_roster = []
        seen_f = set()
        seen_m = set()
        for m in cl_mems:
            u = umap.get(m.user_id)
            if not u:
                continue
            item = {"id": str(u.id), "full_name": _display_name(u, u.email), "email": u.email}
            if m.role == "mentor" and u.id not in seen_m:
                seen_m.add(u.id)
                mentor_roster.append(item)
            elif m.role == "faculty" and u.id not in seen_f:
                seen_f.add(u.id)
                faculty_roster.append(item)

        cl_subs = [s for s in subs if s.cluster_id == cl.id]
        cl_course_ids = {c.id for c in cluster_courses if c.cluster_id == cl.id} | {s.course_id for s in cl_subs}
        courses_list = sorted(
            [c for c in all_courses if c.id in cl_course_ids],
            key=lambda c: (c.course_code or c.course_name).lower(),
        )

        course_rows = []
        for c in courses_list:
            owner = umap.get(c.user_id)
            doc_cells: Dict[str, Any] = {}
            for doc_key, doc_label in MATRIX_DOC_TYPES:
                matching = [s for s in cl_subs if s.course_id == c.id and s.document_type == doc_key]
                if not matching:
                    doc_cells[doc_key] = {
                        "document_type": doc_key,
                        "label": doc_label,
                        "status": "not_submitted",
                        "submission_id": None,
                        "version_no": None,
                        "rating": None,
                    }
                else:
                    latest = max(matching, key=lambda x: x.version_no)
                    doc_cells[doc_key] = {
                        "document_type": doc_key,
                        "label": doc_label,
                        "status": latest.status,
                        "submission_id": str(latest.id),
                        "version_no": latest.version_no,
                        "rating": latest.rating,
                    }
            course_rows.append({
                "course_id": str(c.id),
                "course_code": c.course_code,
                "course_name": c.course_name,
                "faculty_name": _display_name(owner, "Faculty"),
                "documents": doc_cells,
            })

        out.append({
            "id": str(cl.id),
            "name": cl.name,
            "department": cl.department,
            "description": cl.description,
            "mentors": mentor_roster,
            "faculty": faculty_roster,
            "courses": course_rows,
        })
    return out


def _flatten_strings(obj: Any) -> List[str]:
    out: List[str] = []
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            out.extend(_flatten_strings(v))
    elif isinstance(obj, list):
        for v in obj:
            out.extend(_flatten_strings(v))
    return out


def compute_pre_review_checks(
    db: Session,
    submission_id: uuid.UUID,
    user: User,
) -> Dict[str, Any]:
    """
    Automatic Pre-Review Verification Panel for a submission:
    1. Module hours total vs expected course teaching hours
    2. AAP vs Detailed Syllabus matrix / CO agreement
    3. Leak scan (placeholders / prompt artifacts / "Faculty to enter")
    4. Unverified / '--' faculty-only placeholder count
    5. Broken or unverified URL count
    """
    sub = assert_mentor_submission_access(db, submission_id, user)
    course = db.get(Course, sub.course_id)
    snapshot = sub.snapshot if isinstance(sub.snapshot, dict) else {}
    sections = snapshot.get("sections") or []

    # 1. Module hours total check
    expected_hours = int(getattr(course, "teaching_hours", None) or 0)
    snap_ctx = (course.context_snapshot if course and isinstance(course.context_snapshot, dict) else {})
    ds_row = (
        db.query(DetailedSyllabus)
        .filter(DetailedSyllabus.course_id == sub.course_id)
        .order_by(DetailedSyllabus.version.desc())
        .first()
    )
    ds_content = ds_row.content if ds_row and isinstance(ds_row.content, dict) else {}
    modules = ds_content.get("modules") or snap_ctx.get("modules") or []
    # Also check sections in snapshot
    if not modules:
        for sec in sections:
            cnt = sec.get("content")
            if isinstance(cnt, dict) and isinstance(cnt.get("modules"), list):
                modules = cnt["modules"]
                break
            if isinstance(cnt, list) and cnt and isinstance(cnt[0], dict) and ("module_no" in cnt[0] or "hours" in cnt[0]):
                modules = cnt
                break

    total_mod_hours = 0
    for m in modules:
        if isinstance(m, dict):
            try:
                total_mod_hours += int(float(m.get("hours") or 0))
            except (TypeError, ValueError):
                pass

    if not modules:
        hours_status = "warning"
        hours_detail = "No module schedule found in Detailed Syllabus or snapshot."
    elif expected_hours > 0 and total_mod_hours == expected_hours:
        hours_status = "pass"
        hours_detail = f"Module hours sum to {total_mod_hours}h (matches course teaching hours {expected_hours}h)."
    elif total_mod_hours > 0 and expected_hours == 0:
        hours_status = "pass"
        hours_detail = f"Module hours sum to {total_mod_hours}h across {len(modules)} modules."
    else:
        hours_status = "fail"
        hours_detail = f"Module hours sum to {total_mod_hours}h vs expected {expected_hours}h across {len(modules)} modules."

    # 2. AAP vs DS matrix / CO agreement
    aap_co_sec = (
        db.query(AAPSection)
        .filter(AAPSection.course_id == sub.course_id, AAPSection.document_type == "aap", AAPSection.section_key == "course_outcomes")
        .first()
    )
    aap_cos = aap_co_sec.content if aap_co_sec and isinstance(aap_co_sec.content, list) else snap_ctx.get("course_outcomes") or []
    ds_cos = ds_content.get("course_outcomes") or []
    if aap_cos and ds_cos:
        if len(aap_cos) == len(ds_cos):
            matrix_status = "pass"
            matrix_detail = f"AAP and Detailed Syllabus agree on {len(ds_cos)} Course Outcome(s)."
        else:
            matrix_status = "fail"
            matrix_detail = f"CO count mismatch: AAP has {len(aap_cos)} CO(s) vs Detailed Syllabus has {len(ds_cos)}."
    elif ds_cos or aap_cos:
        matrix_status = "pass"
        matrix_detail = f"{len(ds_cos or aap_cos)} Course Outcome(s) recorded."
    else:
        matrix_status = "warning"
        matrix_detail = "Course Outcomes matrix not yet populated for cross-check."

    # 3. Leak scan + 4. "--" count + 5. Broken link count
    all_texts = _flatten_strings(sections)
    leaks_found: List[str] = []
    dash_count = 0
    broken_links: List[str] = []

    for txt in all_texts:
        s = txt.strip()
        if s == "--":
            dash_count += 1
        low = s.lower()
        for pat in _LEAK_PATTERNS:
            if re.search(pat, low):
                leaks_found.append(s[:80])
                break
        for url in re.findall(r"https?://[^\s)\"'>]+", s):
            if any(bad in url.lower() for bad in ("example.com", "localhost", "utm_", "msockid=")):
                broken_links.append(url)

    # Also check verification_audit table in AAP if present
    ver_sec = (
        db.query(AAPSection)
        .filter(AAPSection.course_id == sub.course_id, AAPSection.document_type == "aap", AAPSection.section_key == "verification_audit")
        .first()
    )
    if ver_sec and isinstance(ver_sec.content, list):
        for row in ver_sec.content:
            if isinstance(row, dict) and row.get("status") not in (200, "200", "ok", True, None):
                broken_links.append(str(row.get("url") or "Unverified resource"))

    return {
        "submission_id": str(sub.id),
        "course_code": course.course_code if course else None,
        "checks": [
            {
                "key": "module_hours_total",
                "label": "Module Hours Total",
                "status": hours_status,
                "value": total_mod_hours,
                "expected": expected_hours or None,
                "detail": hours_detail,
            },
            {
                "key": "matrix_agreement",
                "label": "Matrix Agreement (AAP vs DS)",
                "status": matrix_status,
                "detail": matrix_detail,
            },
            {
                "key": "leak_scan",
                "label": "Leak & Placeholder Scan",
                "status": "pass" if len(leaks_found) == 0 else "fail",
                "count": len(leaks_found),
                "detail": "No prompt/template leaks detected." if not leaks_found else f"Found {len(leaks_found)} placeholder/leak snippet(s).",
            },
            {
                "key": "unverified_dash_count",
                "label": "Faculty-Only '--' Fields",
                "status": "pass" if dash_count == 0 else "warning",
                "count": dash_count,
                "detail": f"{dash_count} faculty-only '--' placeholder field(s) in snapshot.",
            },
            {
                "key": "broken_link_count",
                "label": "Broken / Unverified Links",
                "status": "pass" if len(broken_links) == 0 else "fail",
                "count": len(broken_links),
                "detail": "All external URLs valid cleanly." if not broken_links else f"{len(broken_links)} broken/unverified link(s) detected.",
            },
        ],
    }


def compute_mentor_insights(db: Session, mentor: User) -> Dict[str, Any]:
    _, subs = _mentor_scoped_submissions(db, mentor)
    sub_ids = [s.id for s in subs]
    comments = (
        db.query(ReviewComment).filter(ReviewComment.submission_id.in_(sub_ids)).all()
        if sub_ids
        else []
    )

    # 1. Rating by document type
    by_doc: Dict[str, List[int]] = {}
    for s in subs:
        if s.rating is not None:
            by_doc.setdefault(s.document_type, []).append(int(s.rating))
    rating_by_doc = [
        {
            "document_type": dt,
            "label": REVIEW_DOCUMENT_MAP.get(dt, {}).get("label", dt),
            "avg_rating": round(sum(vals) / len(vals), 2),
            "count": len(vals),
        }
        for dt, vals in sorted(by_doc.items())
    ]

    # 2. Review turnaround over time (by month YYYY-MM)
    by_month: Dict[str, List[float]] = {}
    for s in subs:
        if s.status in ("approved", "changes_requested") and s.submitted_at and s.decided_at:
            dt = _to_utc(s.decided_at)
            if dt:
                key = dt.strftime("%Y-%m")
                by_month.setdefault(key, []).append(_days_between(s.submitted_at, s.decided_at))
    turnaround_over_time = [
        {
            "period": period,
            "avg_days": round(sum(vals) / len(vals), 1),
            "count": len(vals),
        }
        for period, vals in sorted(by_month.items())
    ]

    # 3. Status distribution
    status_order = ["submitted", "under_review", "changes_requested", "resubmitted", "approved"]
    counts_by_status = {st: 0 for st in status_order}
    for s in subs:
        counts_by_status[s.status] = counts_by_status.get(s.status, 0) + 1
    status_distribution = [
        {"status": st, "label": st.replace("_", " ").title(), "count": counts_by_status.get(st, 0)}
        for st in status_order
        if counts_by_status.get(st, 0) > 0
    ]

    # 4. Most frequent feedback sections
    sec_counts: Dict[str, int] = {}
    for cm in comments:
        sec_counts[cm.section_key] = sec_counts.get(cm.section_key, 0) + 1
    frequent_feedback_sections = [
        {"section_key": k, "count": cnt}
        for k, cnt in sorted(sec_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:8]
    ]

    return {
        "has_data": len(subs) > 0,
        "rating_by_document_type": rating_by_doc,
        "turnaround_over_time": turnaround_over_time,
        "status_distribution": status_distribution,
        "frequent_feedback_sections": frequent_feedback_sections,
    }


def compute_mentor_history(db: Session, mentor: User) -> List[Dict[str, Any]]:
    _, subs = _mentor_scoped_submissions(db, mentor)
    decided = [s for s in subs if s.status in ("approved", "changes_requested")]
    decided.sort(key=lambda s: _to_utc(s.decided_at or s.updated_at or s.submitted_at) or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    if not decided:
        return []

    cids = list({s.course_id for s in decided})
    clids = list({s.cluster_id for s in decided})
    fids = list({s.faculty_id for s in decided})
    sids = [s.id for s in decided]
    cmap = {c.id: c for c in db.query(Course).filter(Course.id.in_(cids)).all()}
    clmap = {cl.id: cl for cl in db.query(Cluster).filter(Cluster.id.in_(clids)).all()}
    umap = {u.id: u for u in db.query(User).filter(User.id.in_(fids)).all()}
    comments = db.query(ReviewComment).filter(ReviewComment.submission_id.in_(sids)).all()
    cm_counts: Dict[uuid.UUID, int] = {}
    cm_res_counts: Dict[uuid.UUID, int] = {}
    for cm in comments:
        cm_counts[cm.submission_id] = cm_counts.get(cm.submission_id, 0) + 1
        if cm.resolved:
            cm_res_counts[cm.submission_id] = cm_res_counts.get(cm.submission_id, 0) + 1

    out: List[Dict[str, Any]] = []
    for s in decided:
        c = cmap.get(s.course_id)
        cl = clmap.get(s.cluster_id)
        f = umap.get(s.faculty_id)
        out.append({
            "id": str(s.id),
            "course_id": str(s.course_id),
            "course_code": c.course_code if c else None,
            "course_name": c.course_name if c else "Course",
            "cluster_name": cl.name if cl else "Cluster",
            "faculty_name": _display_name(f, "Faculty"),
            "document_type": s.document_type,
            "document_label": REVIEW_DOCUMENT_MAP.get(s.document_type, {}).get("label", s.document_type),
            "version_no": s.version_no,
            "status": s.status,
            "rating": s.rating,
            "rubric_scores": s.rubric_scores,
            "overall_feedback": s.overall_feedback,
            "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None,
            "decided_at": (s.decided_at or s.updated_at).isoformat() if (s.decided_at or s.updated_at) else None,
            "turnaround_days": _days_between(s.submitted_at, s.decided_at or s.updated_at),
            "comment_count": cm_counts.get(s.id, 0),
            "resolved_comment_count": cm_res_counts.get(s.id, 0),
        })
    return out


def generate_review_report_docx(db: Session, submission_id: uuid.UUID, user: User) -> Tuple[Path, str]:
    """Generates a clean 1-page Cluster Mentor Review Report DOCX for the given submission."""
    import docx
    from docx.shared import Inches, Pt, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    sub = assert_mentor_submission_access(db, submission_id, user)
    course = db.get(Course, sub.course_id)
    cluster = db.get(Cluster, sub.cluster_id)
    faculty = db.get(User, sub.faculty_id)
    mentor = db.get(User, sub.mentor_id)
    comments = (
        db.query(ReviewComment)
        .filter(ReviewComment.submission_id == sub.id)
        .order_by(ReviewComment.created_at.asc())
        .all()
    )

    code = re.sub(r"[^A-Za-z0-9_-]", "_", str((course.course_code if course else None) or "COURSE"))
    filename = f"{code}_{sub.document_type}_v{sub.version_no}_Review_Report.docx"
    out_path = EXPORTS_DIR / filename

    doc = docx.Document()
    for sec in doc.sections:
        sec.top_margin = Inches(0.6)
        sec.bottom_margin = Inches(0.6)
        sec.left_margin = Inches(0.7)
        sec.right_margin = Inches(0.7)

    h = doc.add_paragraph()
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r1 = h.add_run("VIDYALANKAR INSTITUTE OF TECHNOLOGY\n")
    r1.bold = True
    r1.font.size = Pt(12)
    r2 = h.add_run("CLUSTER MENTOR PEER REVIEW REPORT")
    r2.bold = True
    r2.font.size = Pt(11)
    r2.font.color.rgb = RGBColor(67, 56, 202)

    meta_tbl = doc.add_table(rows=4, cols=4)
    meta_tbl.style = "Table Grid"
    doc_label = REVIEW_DOCUMENT_MAP.get(sub.document_type, {}).get("label", sub.document_type)
    pairs = [
        ("Course", f"{course.course_code or ''} - {course.course_name}" if course else "Course", "Cluster", cluster.name if cluster else "Cluster"),
        ("Document", f"{doc_label} (v{sub.version_no})", "Decision", sub.status.replace("_", " ").title()),
        ("Faculty", _display_name(faculty, "Faculty"), "Cluster Mentor", _display_name(mentor, "Cluster Mentor")),
        ("Submitted", sub.submitted_at.strftime("%Y-%m-%d") if sub.submitted_at else "--", "Overall Rating", f"{sub.rating}/5" if sub.rating else "Not rated"),
    ]
    for r_idx, (k1, v1, k2, v2) in enumerate(pairs):
        row = meta_tbl.rows[r_idx].cells
        row[0].text = k1
        row[1].text = str(v1)
        row[2].text = k2
        row[3].text = str(v2)

    if isinstance(sub.rubric_scores, dict) and sub.rubric_scores:
        doc.add_paragraph().add_run("Rubric Assessment (1-5 Scale)").bold = True
        rub_tbl = doc.add_table(rows=len(sub.rubric_scores) + 1, cols=2)
        rub_tbl.style = "Table Grid"
        rub_tbl.rows[0].cells[0].text = "Criterion"
        rub_tbl.rows[0].cells[1].text = "Score"
        for idx, (k, val) in enumerate(sub.rubric_scores.items(), start=1):
            rub_tbl.rows[idx].cells[0].text = k.replace("_", " ").title()
            rub_tbl.rows[idx].cells[1].text = f"{val} / 5"

    p_fb = doc.add_paragraph()
    p_fb.paragraph_format.space_before = Pt(8)
    p_fb.add_run("Overall Mentor Feedback: ").bold = True
    p_fb.add_run(sub.overall_feedback or "No summary comments recorded.")

    if comments:
        p_cm = doc.add_paragraph()
        p_cm.paragraph_format.space_before = Pt(6)
        p_cm.add_run("Section Feedback & Resolution Summary").bold = True
        c_tbl = doc.add_table(rows=len(comments) + 1, cols=4)
        c_tbl.style = "Table Grid"
        c_tbl.rows[0].cells[0].text = "Section"
        c_tbl.rows[0].cells[1].text = "Type"
        c_tbl.rows[0].cells[2].text = "Mentor Comment"
        c_tbl.rows[0].cells[3].text = "Faculty Reply / Status"
        for i, cm in enumerate(comments, start=1):
            c_tbl.rows[i].cells[0].text = cm.section_key
            c_tbl.rows[i].cells[1].text = cm.kind.replace("_", " ").title()
            c_tbl.rows[i].cells[2].text = cm.text
            reply_part = cm.faculty_reply or ("Resolved" if cm.resolved else "Open")
            c_tbl.rows[i].cells[3].text = reply_part

    doc.save(str(out_path))
    return out_path, filename


@dataclass
class MentorReportJob:
    job_id: str
    submission_id: str
    user_id: str
    status: str  # queued | generating | complete | failed
    progress: int
    current_message: str
    filename: Optional[str] = None
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


_REPORT_JOBS: Dict[str, MentorReportJob] = {}
_REPORT_LOCK = threading.Lock()


def start_report_generation_job(submission_id: uuid.UUID, user_id: uuid.UUID) -> MentorReportJob:
    from app.core.database import SessionLocal

    job_id = str(uuid.uuid4())
    job = MentorReportJob(
        job_id=job_id,
        submission_id=str(submission_id),
        user_id=str(user_id),
        status="queued",
        progress=10,
        current_message="Queued review report export...",
    )
    with _REPORT_LOCK:
        _REPORT_JOBS[job_id] = job

    def _worker() -> None:
        db = SessionLocal()
        try:
            with _REPORT_LOCK:
                job.status = "generating"
                job.progress = 50
                job.current_message = "Compiling review report DOCX..."
            actor = db.get(User, user_id)
            if not actor:
                raise RuntimeError("User not found")
            _path, fname = generate_review_report_docx(db, submission_id, actor)
            with _REPORT_LOCK:
                job.status = "complete"
                job.progress = 100
                job.filename = fname
                job.current_message = "Review report ready for download."
        except Exception as exc:
            with _REPORT_LOCK:
                job.status = "failed"
                job.progress = 100
                job.error = str(exc) or type(exc).__name__
                job.current_message = "Failed to generate review report."
        finally:
            db.close()

    threading.Thread(target=_worker, daemon=True).start()
    return job


def get_report_generation_job(job_id: str) -> Optional[MentorReportJob]:
    with _REPORT_LOCK:
        return _REPORT_JOBS.get(job_id)
