"""
Cluster Mentor Review Workflow Domain Service (Phase A & Phase B backend core).

Handles:
- Explicit document-type mapping (including Lecturer Guide -> Course Handbook and Lecturer Notes note)
- Separate three-state lifecycle computation: ai_generated | faculty_approved | mentor_approved
- Role and cluster-membership access control guards (403/404 for unauthorized actors)
- Immutable frozen JSON snapshot capture at submit/resubmit time + inter-version section diffing
- Cluster creation, member assignment, and default cluster seeding (ML, Data Visualisation, NLP)
"""

from __future__ import annotations

import copy
import json
import uuid
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.aap_section import AAPSection
from app.models.course import Course
from app.models.detailed_syllabus import DetailedSyllabus
from app.models.question_paper import QuestionPaper
from app.models.review import (
    Cluster,
    ClusterMembership,
    Notification,
    ReviewComment,
    ReviewEvent,
    ReviewSubmission,
)
from app.models.user import User
from app.services.document_schemas import DOCUMENT_DISPLAY_NAMES, DOCUMENT_SECTIONS_MAP

# Canonical document type mapping between review workflow names and existing CourseCraft generators/schemas.
# Notably:
#   - "lecturer_guide" maps directly to "handbook" (Course Handbook / Lecturer Guide in handbook_generator.py)
#   - "question_paper_audit" maps directly to "audit" (Question Paper Audit in audit_generator.py)
#   - "lecturer_notes" has NO standalone document generator in CourseCraft (module lecture notes live inside
#     handbook.module_topic_blocks); we document this gap cleanly rather than inventing a new generator.
REVIEW_DOCUMENT_MAP: Dict[str, Dict[str, Any]] = {
    "aap": {
        "canonical_type": "aap",
        "internal_type": "aap",
        "label": "Academic Activity Plan (AAP)",
        "has_equivalent": True,
        "notes": "Maps directly to aap (templates/AAP template.docx via aap_generator.py).",
    },
    "detailed_syllabus": {
        "canonical_type": "detailed_syllabus",
        "internal_type": "detailed_syllabus",
        "label": "Detailed Syllabus",
        "has_equivalent": True,
        "notes": "Maps directly to detailed_syllabus (detailed_syllabus_studio_docx.py / detailed_syllabus_generator.py).",
    },
    "question_paper": {
        "canonical_type": "question_paper",
        "internal_type": "question_paper",
        "label": "Question Paper",
        "has_equivalent": True,
        "notes": "Maps directly to question_paper (question_paper_generator.py).",
    },
    "question_paper_audit": {
        "canonical_type": "question_paper_audit",
        "internal_type": "audit",
        "label": "Question Paper Audit",
        "has_equivalent": True,
        "notes": "Maps to audit (audit_generator.py).",
    },
    "audit": {
        "canonical_type": "question_paper_audit",
        "internal_type": "audit",
        "label": "Question Paper Audit",
        "has_equivalent": True,
        "notes": "Alias of question_paper_audit -> audit (audit_generator.py).",
    },
    "lecturer_guide": {
        "canonical_type": "lecturer_guide",
        "internal_type": "handbook",
        "label": "Lecturer Guide (Course Handbook)",
        "has_equivalent": True,
        "notes": "Maps to handbook (Course Handbook / Lecturer Guide via handbook_generator.py).",
    },
    "handbook": {
        "canonical_type": "lecturer_guide",
        "internal_type": "handbook",
        "label": "Lecturer Guide (Course Handbook)",
        "has_equivalent": True,
        "notes": "Alias of lecturer_guide -> handbook (handbook_generator.py).",
    },
    "lecturer_notes": {
        "canonical_type": "lecturer_notes",
        "internal_type": None,
        "label": "Lecturer Notes",
        "has_equivalent": False,
        "notes": "No standalone Lecturer Notes generator exists in CourseCraft (module lecture notes are subsections of handbook).",
    },
}

DEFAULT_CLUSTERS: List[Dict[str, str]] = [
    {"name": "Computer Networks", "department": "Information Technology", "description": "Computer Networks, Protocols, Distributed Systems cluster"},
    {"name": "Cyber Security", "department": "Information Technology", "description": "Information Security, Cryptography, Network Defense cluster"},
    {"name": "Data Visualisation", "department": "Information Technology", "description": "Data Analytics, Visualisation, and Business Intelligence cluster"},
    {"name": "Database Systems", "department": "Information Technology", "description": "Database Management Systems, Data Warehousing, NoSQL cluster"},
    {"name": "Machine Learning", "department": "Information Technology", "description": "AI, Machine Learning, Deep Learning, and Pattern Recognition cluster"},
    {"name": "Natural Language Processing", "department": "Information Technology", "description": "Natural Language Processing, Text Mining, and Computational Linguistics cluster"},
    {"name": "Operating Systems", "department": "Information Technology", "description": "Operating Systems, System Programming, Virtualization cluster"},
    {"name": "Software Engineering", "department": "Information Technology", "description": "Software Engineering, DevOps, Architecture, Testing cluster"},
]


def normalize_department(department: Optional[str]) -> str:
    """Normalizes common VIT department abbreviations (e.g. INFT / IT <-> Information Technology)."""
    raw = str(department or "").strip()
    low = raw.lower()
    if low in {"it", "inft", "information technology", "info tech", "infotech", "i.t.", "dept of it", "department of information technology"}:
        return "Information Technology"
    if low in {"cs", "ce", "comps", "cmpn", "computer", "computer engineering", "computer science"}:
        return "Computer Engineering"
    if low in {"extc", "et", "electronics", "electronics and telecommunication"}:
        return "Electronics & Telecommunication"
    if low in {"ec", "etrx", "electronics engineering"}:
        return "Electronics Engineering"
    if low in {"biomed", "bm", "biomedical", "biomedical engineering"}:
        return "Biomedical Engineering"
    return raw


def normalize_review_document_type(raw_doc_type: str) -> Dict[str, Any]:
    key = str(raw_doc_type or "").strip().lower()
    entry = REVIEW_DOCUMENT_MAP.get(key)
    if not entry:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported document_type '{raw_doc_type}'. Expected one of {sorted(REVIEW_DOCUMENT_MAP.keys())}.",
        )
    return entry


RUBRIC_CRITERIA: Tuple[str, ...] = (
    "syllabus_coverage",
    "co_po_pso_mapping",
    "assessment_alignment",
    "resource_quality",
    "presentation",
)


def compute_rubric_rating(
    rubric_scores: Optional[Dict[str, Any]],
    explicit_rating: Optional[int] = None,
) -> Tuple[Optional[Dict[str, int]], Optional[int]]:
    """
    Validates 5-criterion rubric scores (1..5 each) and computes rounded average -> rating
    unless mentor explicitly supplied an edited rating override (also 1..5).
    """
    if rubric_scores is None:
        return None, explicit_rating
    cleaned: Dict[str, int] = {}
    for k in RUBRIC_CRITERIA:
        if k in rubric_scores and rubric_scores[k] is not None:
            val = int(rubric_scores[k])
            if val < 1 or val > 5:
                raise HTTPException(status_code=422, detail=f"Rubric criterion '{k}' must be between 1 and 5")
            cleaned[k] = val
    if not cleaned:
        return None, explicit_rating
    if explicit_rating is not None:
        return cleaned, explicit_rating
    avg_rounded = max(1, min(5, int(round(sum(cleaned.values()) / len(cleaned)))))
    return cleaned, avg_rounded


def get_user_roles(db: Session, user: User) -> List[str]:
    """Combines explicit `user.roles` column with live ClusterMembership roles without forcing faculty on mentor-only users."""
    raw = list(user.roles) if isinstance(getattr(user, "roles", None), list) and user.roles else []
    roles: List[str] = [str(r) for r in raw if r]
    if not roles:
        roles = ["faculty"]

    mems = db.query(ClusterMembership.role).filter(ClusterMembership.user_id == user.id).all()
    mem_roles = {m[0] for m in mems}
    if "mentor" in mem_roles and "cluster_mentor" not in roles:
        roles.append("cluster_mentor")
    if "faculty" in mem_roles and "faculty" not in roles:
        roles.insert(0, "faculty")
    return list(dict.fromkeys(roles))


def sync_user_role_flag(db: Session, user: User, role_name: str) -> None:
    roles = list(user.roles) if isinstance(user.roles, list) else ["faculty"]
    mapped = "cluster_mentor" if role_name in ("mentor", "cluster_mentor") else role_name
    if mapped not in roles:
        roles.append(mapped)
        user.roles = roles
        db.add(user)


def create_cluster_and_assign_member(
    db: Session,
    *,
    cluster_name: str,
    department: Optional[str] = None,
    description: Optional[str] = None,
    user: Optional[User] = None,
    member_role: Optional[str] = None,
) -> Cluster:
    """Idempotently creates/loads a Cluster and optionally assigns `user` as 'faculty' or 'mentor'."""
    cluster = (
        db.query(Cluster)
        .filter(Cluster.name == cluster_name, Cluster.department == department)
        .first()
    )
    if not cluster:
        cluster = Cluster(
            id=uuid.uuid4(),
            name=cluster_name,
            department=department,
            description=description,
        )
        db.add(cluster)
        db.flush()

    if user is not None and member_role:
        norm_role = "mentor" if member_role in ("mentor", "cluster_mentor") else "faculty"
        existing_mem = (
            db.query(ClusterMembership)
            .filter(
                ClusterMembership.user_id == user.id,
                ClusterMembership.cluster_id == cluster.id,
                ClusterMembership.role == norm_role,
            )
            .first()
        )
        if not existing_mem:
            db.add(ClusterMembership(
                id=uuid.uuid4(),
                user_id=user.id,
                cluster_id=cluster.id,
                role=norm_role,
            ))
        sync_user_role_flag(db, user, norm_role)
        db.flush()
    return cluster


def seed_default_clusters(db: Session, *, is_demo: bool = False) -> List[Cluster]:
    """Seeds standard IT clusters alphabetically cleanly and idempotently."""
    created: List[Cluster] = []
    for item in DEFAULT_CLUSTERS:
        c = create_cluster_and_assign_member(
            db,
            cluster_name=item["name"],
            department=item["department"],
            description=item["description"],
        )
        if is_demo and not getattr(c, "is_demo", False):
            c.is_demo = True
            db.add(c)
        created.append(c)
    db.commit()
    return sorted(created, key=lambda x: x.name.lower())


def assert_user_is_cluster_member(
    db: Session,
    *,
    user: User,
    cluster_id: uuid.UUID,
    role: str,
) -> ClusterMembership:
    norm_role = "mentor" if role in ("mentor", "cluster_mentor") else "faculty"
    mem = (
        db.query(ClusterMembership)
        .filter(
            ClusterMembership.user_id == user.id,
            ClusterMembership.cluster_id == cluster_id,
            ClusterMembership.role == norm_role,
        )
        .first()
    )
    if not mem:
        raise HTTPException(
            status_code=403,
            detail=f"User does not hold '{norm_role}' membership for the requested cluster.",
        )
    return mem


def assert_faculty_submission_access(
    db: Session,
    submission_id: uuid.UUID,
    user: User,
) -> ReviewSubmission:
    sub = db.get(ReviewSubmission, submission_id)
    if not sub:
        raise HTTPException(status_code=404, detail="Review submission not found")
    if sub.faculty_id != user.id:
        raise HTTPException(status_code=403, detail="Only the submitting faculty owner can access this submission")
    return sub


def assert_mentor_submission_access(
    db: Session,
    submission_id: uuid.UUID,
    user: User,
) -> ReviewSubmission:
    sub = db.get(ReviewSubmission, submission_id)
    if not sub:
        raise HTTPException(status_code=404, detail="Review submission not found")
    assert_user_is_cluster_member(db, user=user, cluster_id=sub.cluster_id, role="mentor")
    return sub


def assert_submission_participant_access(
    db: Session,
    submission_id: uuid.UUID,
    user: User,
) -> Tuple[ReviewSubmission, str]:
    """Allows either the owning faculty OR a mentor belonging to `sub.cluster_id` (403 for all others)."""
    sub = db.get(ReviewSubmission, submission_id)
    if not sub:
        raise HTTPException(status_code=404, detail="Review submission not found")
    is_mentor = (
        db.query(ClusterMembership.id)
        .filter(
            ClusterMembership.user_id == user.id,
            ClusterMembership.cluster_id == sub.cluster_id,
            ClusterMembership.role == "mentor",
        )
        .first()
        is not None
    )
    if sub.faculty_id == user.id and is_mentor:
        # User holds both roles; treat as mentor if explicitly assigned mentor else faculty owner
        return sub, ("mentor" if sub.mentor_id == user.id else "faculty")
    if is_mentor:
        return sub, "mentor"
    if sub.faculty_id == user.id:
        return sub, "faculty"
    raise HTTPException(status_code=403, detail="Access denied: you are neither the course faculty nor a mentor of this cluster")


def is_document_faculty_approved(db: Session, course: Course, raw_doc_type: str) -> Tuple[bool, str, Dict[str, Any]]:
    """Checks whether `(course, document_type)` is currently Faculty-approved."""
    meta = normalize_review_document_type(raw_doc_type)
    if not meta["has_equivalent"]:
        return False, meta["notes"], meta

    internal = meta["internal_type"]
    canonical_defs = DOCUMENT_SECTIONS_MAP.get(internal, [])
    sec_rows = (
        db.query(AAPSection)
        .filter(AAPSection.course_id == course.id, AAPSection.document_type == internal)
        .all()
    )
    sec_by_key = {s.section_key: s for s in sec_rows}

    if canonical_defs:
        total = len(canonical_defs)
        appr = sum(
            1
            for d in canonical_defs
            if d["key"] in sec_by_key and (sec_by_key[d["key"]].status == "approved" or bool(sec_by_key[d["key"]].approved))
        )
        if appr >= total and total > 0:
            return True, f"All {total} {meta['label']} sections faculty-approved", meta

    # Fallbacks for dedicated Studio models when sections were approved via Studio endpoints
    if internal == "detailed_syllabus":
        ds_row = (
            db.query(DetailedSyllabus)
            .filter(DetailedSyllabus.course_id == course.id, DetailedSyllabus.status == "Approved")
            .first()
        )
        if ds_row:
            return True, "Detailed Syllabus approved in Studio", meta
    if internal == "question_paper":
        qp_row = (
            db.query(QuestionPaper)
            .filter(QuestionPaper.course_id == course.id, QuestionPaper.status.in_(["Approved", "Exported"]))
            .first()
        )
        if qp_row:
            return True, "Question Paper approved in Studio", meta

    return False, f"Document '{meta['label']}' must be Faculty-approved before submitting for Cluster Mentor review.", meta


def compute_document_lifecycle_state(db: Session, course: Course, raw_doc_type: str) -> Dict[str, Any]:
    """
    Strictly separates the three document states per (course, document_type):
      1. ai_generated ("AI generated")
      2. faculty_approved ("Faculty approved")
      3. mentor_approved ("Mentor approved")
    Independent per document_type — feedback/approval on one never leaks to another.
    """
    meta = normalize_review_document_type(raw_doc_type)
    canon = meta["canonical_type"]
    fac_ok, reason, _ = is_document_faculty_approved(db, course, canon)

    latest_sub = (
        db.query(ReviewSubmission)
        .filter(ReviewSubmission.course_id == course.id, ReviewSubmission.document_type == canon)
        .order_by(ReviewSubmission.version_no.desc())
        .first()
    )
    mentor_ok = bool(latest_sub and latest_sub.status == "approved")

    if mentor_ok:
        state = "mentor_approved"
        badge = "Mentor approved"
    elif fac_ok:
        state = "faculty_approved"
        badge = "Faculty approved"
    else:
        state = "ai_generated"
        badge = ""

    return {
        "document_type": canon,
        "internal_document_type": meta["internal_type"],
        "label": meta["label"],
        "has_equivalent": meta["has_equivalent"],
        "lifecycle_state": state,
        "badge_label": badge,
        "faculty_approved": fac_ok,
        "mentor_approved": mentor_ok,
        "reason": reason,
        "latest_submission_id": str(latest_sub.id) if latest_sub else None,
        "latest_review_status": latest_sub.status if latest_sub else None,
        "latest_version_no": latest_sub.version_no if latest_sub else None,
        "latest_rating": latest_sub.rating if latest_sub else None,
    }


def build_immutable_document_snapshot(db: Session, course: Course, raw_doc_type: str) -> Dict[str, Any]:
    """Builds an immutable frozen JSON copy of the document's sections & metadata at submit time."""
    meta = normalize_review_document_type(raw_doc_type)
    if not meta["has_equivalent"]:
        raise HTTPException(status_code=400, detail=meta["notes"])

    internal = meta["internal_type"]
    canonical_defs = DOCUMENT_SECTIONS_MAP.get(internal, [])
    meta_by_key = {d["key"]: d for d in canonical_defs}

    rows = (
        db.query(AAPSection)
        .filter(AAPSection.course_id == course.id, AAPSection.document_type == internal)
        .all()
    )
    by_key = {r.section_key: r for r in rows}

    sections_payload: List[Dict[str, Any]] = []
    for d in canonical_defs:
        k = d["key"]
        row = by_key.get(k)
        sections_payload.append({
            "section_key": k,
            "title": d["title"],
            "description": d.get("description") or "",
            "content": copy.deepcopy(row.content if row else {}),
            "version": int(row.version) if row and row.version else 1,
            "approved": bool(row and (row.status == "approved" or row.approved)),
        })

    # If Detailed Syllabus Studio has richer content when no AAPSection rows existed, capture it too
    if internal == "detailed_syllabus" and not rows:
        ds_row = (
            db.query(DetailedSyllabus)
            .filter(DetailedSyllabus.course_id == course.id)
            .order_by(DetailedSyllabus.version.desc())
            .first()
        )
        if ds_row and isinstance(ds_row.content, dict):
            for sec in sections_payload:
                k = sec["section_key"]
                if k in ds_row.content and not sec["content"]:
                    sec["content"] = copy.deepcopy(ds_row.content[k])

    return {
        "document_type": meta["canonical_type"],
        "internal_document_type": internal,
        "display_name": DOCUMENT_DISPLAY_NAMES.get(internal, meta["label"]),
        "course": {
            "id": str(course.id),
            "course_name": course.course_name,
            "course_code": course.course_code,
            "semester": course.semester,
            "department": course.department,
            "program": course.program,
        },
        "sections": sections_payload,
    }


def compute_snapshot_diff(
    prev_snapshot: Optional[Dict[str, Any]],
    curr_snapshot: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Compares section contents between two immutable snapshots and identifies changed sections."""
    if not isinstance(prev_snapshot, dict) or not isinstance(curr_snapshot, dict):
        return {"changed_section_keys": [], "diffs": {}}

    prev_map = {
        s.get("section_key"): s.get("content")
        for s in (prev_snapshot.get("sections") or [])
        if isinstance(s, dict) and s.get("section_key")
    }
    curr_map = {
        s.get("section_key"): s.get("content")
        for s in (curr_snapshot.get("sections") or [])
        if isinstance(s, dict) and s.get("section_key")
    }

    changed: List[str] = []
    diffs: Dict[str, Dict[str, Any]] = {}
    all_keys = list(dict.fromkeys([*curr_map.keys(), *prev_map.keys()]))
    for k in all_keys:
        p_val = prev_map.get(k)
        c_val = curr_map.get(k)
        if json.dumps(p_val, sort_keys=True, default=str) != json.dumps(c_val, sort_keys=True, default=str):
            changed.append(k)
            diffs[k] = {
                "previous": copy.deepcopy(p_val),
                "current": copy.deepcopy(c_val),
            }
    return {"changed_section_keys": changed, "diffs": diffs}


def record_review_event(
    db: Session,
    *,
    submission_id: uuid.UUID,
    actor_id: uuid.UUID,
    event: str,
    payload: Optional[Dict[str, Any]] = None,
) -> ReviewEvent:
    ev = ReviewEvent(
        id=uuid.uuid4(),
        submission_id=submission_id,
        actor_id=actor_id,
        event=event,
        payload=payload or {},
    )
    db.add(ev)
    return ev


def push_notification(
    db: Session,
    *,
    user_id: uuid.UUID,
    title: str,
    description: str,
    variant: str = "info",
    submission_id: Optional[uuid.UUID] = None,
    link: Optional[str] = None,
) -> Notification:
    note = Notification(
        id=uuid.uuid4(),
        user_id=user_id,
        submission_id=submission_id,
        title=title[:200],
        description=description,
        variant=variant,
        link=link,
        read=False,
    )
    db.add(note)
    return note
