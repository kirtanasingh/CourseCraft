"""
Phase B API Routes for Cluster Mentor Review Workflow & Notifications:
- Clusters & membership management / seeding
- Per-course three-state document lifecycle status (AI generated | Faculty approved | Mentor approved)
- Faculty review submission, tracking table, feedback detail, comment replies, resubmission
- Mentor assigned queue, section-anchored document viewer + diff, comments, rating, request-changes, approve
- Notification bell feed + read toggles
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.course import Course
from app.models.review import (
    Cluster,
    ClusterMembership,
    ClusterSubject,
    Notification,
    ReviewComment,
    ReviewEvent,
    ReviewSubmission,
)
from app.models.user import User
from app.schemas.reviews import (
    ClusterCreateRequest,
    ClusterMemberInput,
    ClusterResolveResponse,
    ClusterResponse,
    ClusterSubjectMoveRequest,
    ClusterSubjectOut,
    NotificationOut,
    ReviewApproveRequest,
    ReviewCommentCreateRequest,
    ReviewCommentOut,
    ReviewEventOut,
    ReviewRateRequest,
    ReviewReplyRequest,
    ReviewRequestChangesRequest,
    ReviewSubmissionSummaryOut,
    ReviewSubmitRequest,
    UserMini,
)
from app.services.review_workflow_service import (
    REVIEW_DOCUMENT_MAP,
    assert_can_manage_clusters,
    assert_faculty_submission_access,
    assert_mentor_submission_access,
    assert_submission_participant_access,
    assert_user_is_cluster_member,
    build_immutable_document_snapshot,
    compute_document_lifecycle_state,
    compute_rubric_rating,
    compute_snapshot_diff,
    create_cluster_and_assign_member,
    get_user_roles,
    is_document_faculty_approved,
    migrate_legacy_it_clusters,
    move_subject_to_cluster,
    normalize_department,
    normalize_review_document_type,
    push_notification,
    record_review_event,
    resolve_cluster_for_course,
    seed_default_clusters,
)

router = APIRouter(tags=["reviews"])


def _infer_user_display_name(u: Optional[User], fallback: str = "Faculty Member") -> str:
    if not u:
        return fallback
    fn = str(getattr(u, "full_name", "") or "").strip()
    if fn and fn.lower() not in ("faculty member", "user", "course faculty"):
        return fn
    email = str(getattr(u, "email", "") or "").strip()
    if "@" in email:
        local = email.split("@", 1)[0]
        words = [w for w in re.split(r"[._\-]+", local) if w]
        if words:
            return " ".join(w.capitalize() for w in words)
    return fallback


def _user_map(db: Session, user_ids: List[uuid.UUID]) -> Dict[uuid.UUID, User]:
    clean = list({uid for uid in user_ids if uid})
    if not clean:
        return {}
    rows = db.query(User).filter(User.id.in_(clean)).all()
    return {u.id: u for u in rows}


def _serialize_cluster(db: Session, c: Cluster) -> ClusterResponse:
    mems = db.query(ClusterMembership).filter(ClusterMembership.cluster_id == c.id).all()
    umap = _user_map(db, [m.user_id for m in mems])
    mentors: List[UserMini] = []
    faculty: List[UserMini] = []
    for m in mems:
        u = umap.get(m.user_id)
        if not u:
            continue
        mini = UserMini(id=u.id, full_name=_infer_user_display_name(u, u.email), email=u.email)
        if m.role == "mentor":
            mentors.append(mini)
        else:
            faculty.append(mini)
    subj_rows = (
        db.query(ClusterSubject)
        .filter(ClusterSubject.cluster_id == c.id)
        .order_by(ClusterSubject.subject_prefix.asc())
        .all()
    )
    subjects = [
        ClusterSubjectOut(
            id=s.id,
            department=s.department,
            subject_prefix=s.subject_prefix,
            subject_title=s.subject_title,
            cluster_id=s.cluster_id,
        )
        for s in subj_rows
    ]
    return ClusterResponse(
        id=c.id,
        name=c.name,
        department=c.department,
        description=c.description,
        mentors=mentors,
        faculty=faculty,
        subjects=subjects,
    )


def _serialize_submissions(db: Session, subs: List[ReviewSubmission]) -> List[ReviewSubmissionSummaryOut]:
    if not subs:
        return []
    course_ids = list({s.course_id for s in subs})
    cluster_ids = list({s.cluster_id for s in subs})
    user_ids = [s.faculty_id for s in subs] + [s.mentor_id for s in subs]

    cmap = {c.id: c for c in db.query(Course).filter(Course.id.in_(course_ids)).all()}
    clmap = {cl.id: cl for cl in db.query(Cluster).filter(Cluster.id.in_(cluster_ids)).all()}
    umap = _user_map(db, user_ids)

    sub_ids = [s.id for s in subs]
    unresolved_counts: Dict[uuid.UUID, int] = {sid: 0 for sid in sub_ids}
    for cm in db.query(ReviewComment).filter(ReviewComment.submission_id.in_(sub_ids), ReviewComment.resolved == False).all():  # noqa: E712
        unresolved_counts[cm.submission_id] = unresolved_counts.get(cm.submission_id, 0) + 1

    out: List[ReviewSubmissionSummaryOut] = []
    for s in subs:
        c = cmap.get(s.course_id)
        cl = clmap.get(s.cluster_id)
        f = umap.get(s.faculty_id)
        m = umap.get(s.mentor_id)
        doc_info = REVIEW_DOCUMENT_MAP.get(s.document_type, {})
        out.append(
            ReviewSubmissionSummaryOut(
                id=s.id,
                course_id=s.course_id,
                course_name=c.course_name if c else "Course",
                course_code=c.course_code if c else None,
                document_type=s.document_type,
                document_label=doc_info.get("label") or s.document_type.replace("_", " ").title(),
                version_no=s.version_no,
                cluster_id=s.cluster_id,
                cluster_name=cl.name if cl else "Cluster",
                faculty_id=s.faculty_id,
                faculty_name=_infer_user_display_name(f, "Faculty"),
                mentor_id=s.mentor_id,
                mentor_name=_infer_user_display_name(m, "Cluster Mentor"),
                status=s.status,
                rating=s.rating,
                rubric_scores=s.rubric_scores,
                overall_feedback=s.overall_feedback,
                submitted_at=s.submitted_at,
                decided_at=s.decided_at,
                updated_at=s.updated_at or s.submitted_at,
                previous_submission_id=s.previous_submission_id,
                unresolved_comment_count=unresolved_counts.get(s.id, 0),
            )
        )
    return out


def _serialize_comments(db: Session, comments: List[ReviewComment]) -> List[ReviewCommentOut]:
    umap = _user_map(db, [c.author_id for c in comments])
    return [
        ReviewCommentOut(
            id=c.id,
            submission_id=c.submission_id,
            section_key=c.section_key,
            author_id=c.author_id,
            author_name=_infer_user_display_name(umap.get(c.author_id), "Reviewer"),
            kind=c.kind,
            text=c.text,
            resolved=bool(c.resolved),
            faculty_reply=c.faculty_reply,
            resolved_at=c.resolved_at,
            created_at=c.created_at,
        )
        for c in comments
    ]


def _serialize_events(db: Session, events: List[ReviewEvent]) -> List[ReviewEventOut]:
    umap = _user_map(db, [e.actor_id for e in events])
    return [
        ReviewEventOut(
            id=e.id,
            submission_id=e.submission_id,
            actor_id=e.actor_id,
            actor_name=_infer_user_display_name(umap.get(e.actor_id), "User"),
            event=e.event,
            payload=e.payload or {},
            at=e.at,
        )
        for e in events
    ]


# =========================================================================
# Cluster Seed & Membership Endpoints
# =========================================================================

@router.get("/clusters", response_model=List[ClusterResponse])
def list_clusters(
    department: Optional[str] = Query(default=None),
    all_departments: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = db.query(Cluster).order_by(Cluster.name.asc()).all()
    if not rows:
        rows = seed_default_clusters(db)
    elif any(
        normalize_department(c.department) == "Information Technology"
        and (c.name or "").strip().lower() == "machine learning"
        for c in rows
    ):
        # Legacy DB with unmigrated "Machine Learning" cluster -> upgrade cleanly in-place
        rows = seed_default_clusters(db)

    if not all_departments:
        target_dept = normalize_department(department or getattr(current_user, "department", None))
        if target_dept:
            dept_rows = [
                c for c in rows
                if normalize_department(c.department) == target_dept or not (c.department or "").strip()
            ]
            if dept_rows:
                rows = dept_rows
            else:
                rows = []
    rows = sorted(rows, key=lambda c: (c.name or "").lower())
    return [_serialize_cluster(db, c) for c in rows]


@router.get("/clusters/resolve", response_model=ClusterResolveResponse)
def resolve_cluster_endpoint(
    course_code: Optional[str] = Query(default=None),
    course_name: Optional[str] = Query(default=None),
    department: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    norm_dept = normalize_department(department or getattr(current_user, "department", None)) or "Information Technology"
    cl, prefix, is_unassigned = resolve_cluster_for_course(
        db,
        course_code=course_code,
        course_name=course_name,
        department=norm_dept,
    )
    return ClusterResolveResponse(
        cluster_id=cl.id if cl else None,
        cluster_name=cl.name if cl else "Unassigned",
        assigned=cl is not None,
        is_unassigned=is_unassigned,
        subject_prefix=prefix,
        department=norm_dept,
    )


@router.post("/clusters/seed", response_model=List[ClusterResponse])
def seed_clusters_endpoint(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    assert_can_manage_clusters(db, current_user)
    rows = seed_default_clusters(db)
    return [_serialize_cluster(db, c) for c in rows]


@router.post("/clusters", response_model=ClusterResponse, status_code=201)
def create_cluster_endpoint(
    body: ClusterCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    assert_can_manage_clusters(db, current_user)
    dept = normalize_department(body.department) if body.department else (normalize_department(getattr(current_user, "department", None)) or "Information Technology")
    c = create_cluster_and_assign_member(
        db,
        cluster_name=body.name.strip(),
        department=dept,
        description=body.description,
    )
    db.commit()
    db.refresh(c)
    return _serialize_cluster(db, c)


@router.post("/clusters/subjects/move", response_model=ClusterResponse)
def move_cluster_subject_endpoint(
    body: ClusterSubjectMoveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    assert_can_manage_clusters(db, current_user)
    move_subject_to_cluster(
        db,
        subject_prefix=body.subject_prefix,
        target_cluster_id=body.target_cluster_id,
        subject_title=body.subject_title,
        department=body.department or getattr(current_user, "department", None),
    )
    db.commit()
    target = db.get(Cluster, body.target_cluster_id)
    if not target:
        raise HTTPException(status_code=404, detail="Target cluster not found")
    return _serialize_cluster(db, target)


@router.post("/clusters/{cluster_id}/members", response_model=ClusterResponse)
def assign_cluster_member(
    cluster_id: uuid.UUID,
    body: ClusterMemberInput,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    assert_can_manage_clusters(db, current_user)
    cluster = db.get(Cluster, cluster_id)
    if not cluster:
        raise HTTPException(status_code=404, detail="Cluster not found")
    target_user: Optional[User] = None
    if body.user_id:
        target_user = db.get(User, body.user_id)
    elif body.email:
        target_user = db.query(User).filter(User.email == body.email).first()
    if not target_user:
        raise HTTPException(status_code=404, detail="Target user not found")

    create_cluster_and_assign_member(
        db,
        cluster_name=cluster.name,
        department=cluster.department,
        user=target_user,
        member_role=body.role,
    )
    db.commit()
    return _serialize_cluster(db, cluster)


@router.delete("/clusters/{cluster_id}/members/{user_id}", response_model=ClusterResponse)
def remove_cluster_member(
    cluster_id: uuid.UUID,
    user_id: uuid.UUID,
    role: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    assert_can_manage_clusters(db, current_user)
    cluster = db.get(Cluster, cluster_id)
    if not cluster:
        raise HTTPException(status_code=404, detail="Cluster not found")
    q = db.query(ClusterMembership).filter(
        ClusterMembership.cluster_id == cluster_id,
        ClusterMembership.user_id == user_id,
    )
    if role:
        norm_role = "mentor" if role in ("mentor", "cluster_mentor") else "faculty"
        q = q.filter(ClusterMembership.role == norm_role)
    deleted = q.delete(synchronize_session=False)
    if deleted == 0:
        raise HTTPException(status_code=404, detail="Cluster membership not found")
    db.commit()
    return _serialize_cluster(db, cluster)


# =========================================================================
# Per-Course Lifecycle Status (AI generated | Faculty approved | Mentor approved)
# =========================================================================

@router.get("/reviews/course-status/{course_id}")
def get_course_documents_lifecycle(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    course = db.get(Course, course_id)
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")
    is_owner = course.user_id == current_user.id
    is_cluster_mentor = bool(
        course.cluster_id
        and db.query(ClusterMembership.id)
        .filter(
            ClusterMembership.user_id == current_user.id,
            ClusterMembership.cluster_id == course.cluster_id,
            ClusterMembership.role == "mentor",
        )
        .first()
    )
    if not is_owner and not is_cluster_mentor:
        raise HTTPException(status_code=403, detail="Access denied for course status")

    doc_types = ["aap", "detailed_syllabus", "question_paper", "question_paper_audit", "lecturer_guide"]
    statuses = {dt: compute_document_lifecycle_state(db, course, dt) for dt in doc_types}

    # Resolve cluster dynamically from department + course code prefix unless course already explicitly assigned
    norm_dept = normalize_department(getattr(course, "department", None) or getattr(current_user, "department", None)) or "Information Technology"
    resolved_cl, resolved_prefix, is_unassigned = resolve_cluster_for_course(
        db,
        course_code=course.course_code,
        course_name=course.course_name,
        department=norm_dept,
    )
    return {
        "course_id": str(course.id),
        "course_name": course.course_name,
        "course_code": course.course_code,
        "cluster_id": str(course.cluster_id) if course.cluster_id else (str(resolved_cl.id) if resolved_cl else None),
        "suggested_cluster_id": str(resolved_cl.id) if resolved_cl else None,
        "suggested_cluster_name": resolved_cl.name if resolved_cl else "Unassigned",
        "is_unassigned": bool(is_unassigned and not course.cluster_id),
        "subject_prefix": resolved_prefix,
        "documents": statuses,
    }


# =========================================================================
# Faculty Review Workflow Endpoints
# =========================================================================

@router.post("/reviews/submit", status_code=201)
def submit_for_review(
    body: ReviewSubmitRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    course = db.get(Course, body.course_id)
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")
    if course.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Only the course owner can submit documents for review")

    requested_types = [t for t in (body.document_types or []) if str(t).strip()]
    is_batch = body.document_types is not None and len(requested_types) > 0
    if not requested_types:
        if not body.document_type:
            raise HTTPException(status_code=400, detail="Provide document_type or non-empty document_types list.")
        requested_types = [body.document_type]

    cluster = db.get(Cluster, body.cluster_id)
    if not cluster:
        raise HTTPException(status_code=404, detail="Cluster not found")
    mentor_user = db.get(User, body.mentor_id)
    if not mentor_user:
        raise HTTPException(status_code=404, detail="Mentor user not found")

    # Selected mentor MUST be a mentor of the chosen cluster
    assert_user_is_cluster_member(db, user=mentor_user, cluster_id=cluster.id, role="mentor")
    course.cluster_id = cluster.id

    created_subs: List[ReviewSubmission] = []
    submitted_labels: List[str] = []
    seen_canon: set[str] = set()

    for raw_dt in requested_types:
        doc_meta = normalize_review_document_type(raw_dt)
        canon_doc = doc_meta["canonical_type"]
        if canon_doc in seen_canon:
            continue
        seen_canon.add(canon_doc)

        if not doc_meta["has_equivalent"]:
            raise HTTPException(status_code=400, detail=doc_meta["notes"])

        latest = (
            db.query(ReviewSubmission)
            .filter(ReviewSubmission.course_id == course.id, ReviewSubmission.document_type == canon_doc)
            .order_by(ReviewSubmission.version_no.desc())
            .first()
        )
        if latest and latest.status in ("submitted", "under_review", "resubmitted"):
            raise HTTPException(
                status_code=409,
                detail=f"{doc_meta['label']} already has an active submission (v{latest.version_no}, status={latest.status}).",
            )

        next_ver = (latest.version_no + 1) if latest else 1
        snapshot = build_immutable_document_snapshot(db, course, canon_doc)
        lc_state = compute_document_lifecycle_state(db, course, canon_doc)
        snapshot["lifecycle_state_at_submit"] = lc_state["lifecycle_state"]
        sub_status = "resubmitted" if (latest and latest.status == "changes_requested") else "submitted"

        sub = ReviewSubmission(
            id=uuid.uuid4(),
            course_id=course.id,
            document_type=canon_doc,
            version_no=next_ver,
            snapshot=snapshot,
            cluster_id=cluster.id,
            faculty_id=current_user.id,
            mentor_id=mentor_user.id,
            status=sub_status,
            previous_submission_id=latest.id if latest else None,
        )
        db.add(sub)
        db.flush()

        record_review_event(
            db,
            submission_id=sub.id,
            actor_id=current_user.id,
            event="resubmitted" if sub_status == "resubmitted" else "submitted",
            payload={
                "version_no": next_ver,
                "document_type": canon_doc,
                "cluster_id": str(cluster.id),
                "lifecycle_state_at_submit": lc_state["lifecycle_state"],
            },
        )
        created_subs.append(sub)
        submitted_labels.append(f"{doc_meta['label']} (v{next_ver})")

    faculty_disp = _infer_user_display_name(current_user, current_user.email)
    first_sub = created_subs[0]
    if len(created_subs) == 1:
        notif_title = f"New Review Submission: {course.course_code or course.course_name}"
        notif_desc = f"{faculty_disp} submitted {submitted_labels[0]} in {cluster.name}."
    else:
        notif_title = f"New Review Submissions ({len(created_subs)}): {course.course_code or course.course_name}"
        notif_desc = f"{faculty_disp} submitted {', '.join(submitted_labels)} in {cluster.name}."

    push_notification(
        db,
        user_id=mentor_user.id,
        submission_id=first_sub.id,
        title=notif_title,
        description=notif_desc,
        variant="info",
        link=f"/mentor-dashboard?submission={first_sub.id}",
    )
    db.commit()
    for sub in created_subs:
        db.refresh(sub)
    serialized = _serialize_submissions(db, created_subs)
    if is_batch:
        return {"submissions": [s.model_dump() for s in serialized], "count": len(serialized)}
    return serialized[0]


@router.get("/reviews/mine", response_model=List[ReviewSubmissionSummaryOut])
def list_my_submissions(
    course_id: Optional[uuid.UUID] = Query(default=None),
    document_type: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(ReviewSubmission).filter(ReviewSubmission.faculty_id == current_user.id)
    if course_id:
        q = q.filter(ReviewSubmission.course_id == course_id)
    if document_type:
        canon = normalize_review_document_type(document_type)["canonical_type"]
        q = q.filter(ReviewSubmission.document_type == canon)
    if status:
        q = q.filter(ReviewSubmission.status == status)
    subs = q.order_by(ReviewSubmission.updated_at.desc(), ReviewSubmission.submitted_at.desc()).all()
    return _serialize_submissions(db, subs)


@router.get("/reviews/assigned", response_model=List[ReviewSubmissionSummaryOut])
def list_assigned_submissions(
    status: Optional[str] = Query(default=None),
    course_id: Optional[uuid.UUID] = Query(default=None),
    document_type: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    roles = get_user_roles(db, current_user)
    mentor_cluster_ids = [
        m.cluster_id
        for m in db.query(ClusterMembership)
        .filter(ClusterMembership.user_id == current_user.id, ClusterMembership.role == "mentor")
        .all()
    ]
    if "cluster_mentor" not in roles and not mentor_cluster_ids:
        raise HTTPException(status_code=403, detail="Cluster Mentor role required")
    if not mentor_cluster_ids:
        return []

    q = db.query(ReviewSubmission).filter(
        ReviewSubmission.cluster_id.in_(mentor_cluster_ids),
        ReviewSubmission.status != "withdrawn",
    )
    if status:
        q = q.filter(ReviewSubmission.status == status)
    if course_id:
        q = q.filter(ReviewSubmission.course_id == course_id)
    if document_type:
        canon = normalize_review_document_type(document_type)["canonical_type"]
        q = q.filter(ReviewSubmission.document_type == canon)
    subs = q.order_by(ReviewSubmission.submitted_at.desc()).all()
    return _serialize_submissions(db, subs)


@router.post("/reviews/{submission_id}/withdraw", response_model=ReviewSubmissionSummaryOut)
def withdraw_submission(
    submission_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Allows the owning faculty member to withdraw an active pending/submitted/under-review submission."""
    sub = assert_faculty_submission_access(db, submission_id, current_user)
    if sub.status not in ("submitted", "under_review", "resubmitted"):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot withdraw submission in status '{sub.status}'. Only submitted, under review, or resubmitted submissions can be withdrawn.",
        )

    prev_status = sub.status
    sub.status = "withdrawn"
    sub.decided_at = datetime.now(timezone.utc)
    db.add(sub)

    record_review_event(
        db,
        submission_id=sub.id,
        actor_id=current_user.id,
        event="withdrawn",
        payload={"previous_status": prev_status, "version_no": sub.version_no},
    )

    course = db.get(Course, sub.course_id)
    doc_label = REVIEW_DOCUMENT_MAP.get(sub.document_type, {}).get("label") or sub.document_type
    push_notification(
        db,
        user_id=sub.mentor_id,
        submission_id=sub.id,
        title=f"Submission Withdrawn: {course.course_code or course.course_name if course else 'Course'}",
        description=f"{_infer_user_display_name(current_user)} withdrew {doc_label} (v{sub.version_no}).",
        variant="info",
    )
    db.commit()
    db.refresh(sub)
    return _serialize_submissions(db, [sub])[0]


@router.get("/reviews/{submission_id}")
def get_submission_detail(
    submission_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    sub, viewer_role = assert_submission_participant_access(db, submission_id, current_user)
    summary = _serialize_submissions(db, [sub])[0]
    comments = (
        db.query(ReviewComment)
        .filter(ReviewComment.submission_id == sub.id)
        .order_by(ReviewComment.created_at.asc())
        .all()
    )
    events = (
        db.query(ReviewEvent)
        .filter(ReviewEvent.submission_id == sub.id)
        .order_by(ReviewEvent.at.asc())
        .all()
    )

    all_versions = (
        db.query(ReviewSubmission)
        .filter(ReviewSubmission.course_id == sub.course_id, ReviewSubmission.document_type == sub.document_type)
        .order_by(ReviewSubmission.version_no.asc())
        .all()
    )

    diff_info: Dict[str, Any] = {"changed_section_keys": [], "diffs": {}, "previous_unresolved_comments": []}
    if sub.previous_submission_id:
        prev = db.get(ReviewSubmission, sub.previous_submission_id)
        if prev:
            diff = compute_snapshot_diff(prev.snapshot, sub.snapshot)
            prev_unres = (
                db.query(ReviewComment)
                .filter(ReviewComment.submission_id == prev.id, ReviewComment.resolved == False)  # noqa: E712
                .order_by(ReviewComment.created_at.asc())
                .all()
            )
            diff_info = {
                "changed_section_keys": diff["changed_section_keys"],
                "diffs": diff["diffs"],
                "previous_unresolved_comments": [c.model_dump() for c in _serialize_comments(db, prev_unres)],
            }

    return {
        "viewer_role": viewer_role,
        "submission": summary.model_dump(),
        "comments": [c.model_dump() for c in _serialize_comments(db, comments)],
        "history": [e.model_dump() for e in _serialize_events(db, events)],
        "versions": [
            {
                "id": str(v.id),
                "version_no": v.version_no,
                "status": v.status,
                "rating": v.rating,
                "submitted_at": v.submitted_at,
                "decided_at": v.decided_at,
            }
            for v in all_versions
        ],
        "diff": diff_info,
    }


@router.get("/reviews/{submission_id}/document")
def get_submission_document_sections(
    submission_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    sub, viewer_role = assert_submission_participant_access(db, submission_id, current_user)
    if viewer_role == "mentor" and sub.status in ("submitted", "resubmitted"):
        sub.status = "under_review"
        record_review_event(
            db,
            submission_id=sub.id,
            actor_id=current_user.id,
            event="opened",
            payload={"previous_status": "submitted" if sub.version_no == 1 else "resubmitted"},
        )
        db.commit()
        db.refresh(sub)

    snapshot = sub.snapshot if isinstance(sub.snapshot, dict) else {}
    sections = snapshot.get("sections") or []
    comments = (
        db.query(ReviewComment)
        .filter(ReviewComment.submission_id == sub.id)
        .order_by(ReviewComment.created_at.asc())
        .all()
    )
    comments_by_section: Dict[str, List[Dict[str, Any]]] = {}
    for c in _serialize_comments(db, comments):
        comments_by_section.setdefault(c.section_key, []).append(c.model_dump())

    changed_keys: List[str] = []
    section_diffs: Dict[str, Any] = {}
    prev_unresolved: List[Dict[str, Any]] = []
    if sub.previous_submission_id:
        prev = db.get(ReviewSubmission, sub.previous_submission_id)
        if prev:
            diff = compute_snapshot_diff(prev.snapshot, snapshot)
            changed_keys = diff["changed_section_keys"]
            section_diffs = diff["diffs"]
            prev_comments = (
                db.query(ReviewComment)
                .filter(ReviewComment.submission_id == prev.id)
                .order_by(ReviewComment.created_at.asc())
                .all()
            )
            # Highlight unresolved comments (along with faculty replies) for mentor verification
            prev_unresolved = [
                cm.model_dump()
                for cm in _serialize_comments(db, [pc for pc in prev_comments if not pc.resolved or pc.faculty_reply])
            ]

    return {
        "submission": _serialize_submissions(db, [sub])[0].model_dump(),
        "viewer_role": viewer_role,
        "sections": sections,
        "comments_by_section": comments_by_section,
        "changed_section_keys": changed_keys,
        "section_diffs": section_diffs,
        "previous_unresolved_comments": prev_unresolved,
    }


@router.post("/reviews/{submission_id}/reply", response_model=ReviewCommentOut)
def reply_to_review_comment(
    submission_id: uuid.UUID,
    body: ReviewReplyRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    sub = assert_faculty_submission_access(db, submission_id, current_user)
    cm = db.get(ReviewComment, body.comment_id)
    if not cm or cm.submission_id != sub.id:
        raise HTTPException(status_code=404, detail="Comment not found on this submission")

    cm.faculty_reply = body.faculty_reply.strip()
    if body.resolve:
        cm.resolved = True
        cm.resolved_at = datetime.now(timezone.utc)

    record_review_event(
        db,
        submission_id=sub.id,
        actor_id=current_user.id,
        event="replied",
        payload={"comment_id": str(cm.id), "section_key": cm.section_key, "resolved": cm.resolved},
    )
    db.commit()
    db.refresh(cm)
    return _serialize_comments(db, [cm])[0]


@router.post("/reviews/{submission_id}/resubmit", response_model=ReviewSubmissionSummaryOut, status_code=201)
def resubmit_after_changes(
    submission_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    prev_sub = assert_faculty_submission_access(db, submission_id, current_user)
    if prev_sub.status != "changes_requested":
        raise HTTPException(
            status_code=400,
            detail=f"Cannot resubmit from status '{prev_sub.status}'. Resubmit is only allowed when status is 'changes_requested'.",
        )

    course = db.get(Course, prev_sub.course_id)
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")

    doc_meta = normalize_review_document_type(prev_sub.document_type)
    if not doc_meta.get("has_equivalent"):
        raise HTTPException(status_code=400, detail=doc_meta.get("notes") or "Unsupported document type")

    lc_state = compute_document_lifecycle_state(db, course, prev_sub.document_type)
    new_snapshot = build_immutable_document_snapshot(db, course, prev_sub.document_type)
    new_snapshot["lifecycle_state_at_submit"] = lc_state["lifecycle_state"]
    diff = compute_snapshot_diff(prev_sub.snapshot, new_snapshot)
    next_ver = prev_sub.version_no + 1

    new_sub = ReviewSubmission(
        id=uuid.uuid4(),
        course_id=prev_sub.course_id,
        document_type=prev_sub.document_type,
        version_no=next_ver,
        snapshot=new_snapshot,
        cluster_id=prev_sub.cluster_id,
        faculty_id=prev_sub.faculty_id,
        mentor_id=prev_sub.mentor_id,
        status="resubmitted",
        previous_submission_id=prev_sub.id,
    )
    db.add(new_sub)
    db.flush()

    record_review_event(
        db,
        submission_id=new_sub.id,
        actor_id=current_user.id,
        event="resubmitted",
        payload={
            "previous_submission_id": str(prev_sub.id),
            "version_no": next_ver,
            "changed_section_keys": diff["changed_section_keys"],
        },
    )
    record_review_event(
        db,
        submission_id=prev_sub.id,
        actor_id=current_user.id,
        event="resubmitted",
        payload={"next_submission_id": str(new_sub.id), "next_version_no": next_ver},
    )
    push_notification(
        db,
        user_id=prev_sub.mentor_id,
        submission_id=new_sub.id,
        title=f"Document Resubmitted: {course.course_code or course.course_name}",
        description=f"{_infer_user_display_name(current_user)} resubmitted {doc_meta['label']} (v{next_ver}) with {len(diff['changed_section_keys'])} updated section(s).",
        variant="info",
        link=f"/mentor-dashboard?submission={new_sub.id}",
    )
    db.commit()
    db.refresh(new_sub)
    return _serialize_submissions(db, [new_sub])[0]


# =========================================================================
# Mentor Actions
# =========================================================================

@router.post("/reviews/{submission_id}/comments", response_model=ReviewCommentOut, status_code=201)
def add_mentor_comment(
    submission_id: uuid.UUID,
    body: ReviewCommentCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    sub = assert_mentor_submission_access(db, submission_id, current_user)
    if sub.status in ("submitted", "resubmitted"):
        sub.status = "under_review"

    cm = ReviewComment(
        id=uuid.uuid4(),
        submission_id=sub.id,
        section_key=body.section_key.strip(),
        author_id=current_user.id,
        kind=body.kind,
        text=body.text.strip(),
        resolved=False,
    )
    db.add(cm)
    db.flush()

    record_review_event(
        db,
        submission_id=sub.id,
        actor_id=current_user.id,
        event="commented",
        payload={"section_key": cm.section_key, "kind": cm.kind},
    )
    push_notification(
        db,
        user_id=sub.faculty_id,
        submission_id=sub.id,
        title=f"Mentor Comment on Section '{cm.section_key}'",
        description=f"{current_user.full_name} added a {cm.kind.replace('_', ' ')} comment.",
        variant="warning" if cm.kind == "required_change" else "info",
        link=f"/send-for-review?submission={sub.id}",
    )
    db.commit()
    db.refresh(cm)
    return _serialize_comments(db, [cm])[0]


@router.post("/reviews/{submission_id}/rate", response_model=ReviewSubmissionSummaryOut)
def rate_submission(
    submission_id: uuid.UUID,
    body: ReviewRateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    sub = assert_mentor_submission_access(db, submission_id, current_user)
    if sub.status in ("submitted", "resubmitted"):
        sub.status = "under_review"
    cleaned_rubric, final_rating = compute_rubric_rating(body.rubric_scores, body.rating)
    if final_rating is None:
        raise HTTPException(status_code=422, detail="Provide either rating (1-5) or rubric_scores.")
    if cleaned_rubric is not None:
        sub.rubric_scores = cleaned_rubric
    sub.rating = final_rating
    if body.comment and body.comment.strip():
        sub.overall_feedback = body.comment.strip()

    record_review_event(
        db,
        submission_id=sub.id,
        actor_id=current_user.id,
        event="rated",
        payload={"rating": sub.rating, "rubric_scores": sub.rubric_scores, "comment": body.comment},
    )
    db.commit()
    db.refresh(sub)
    return _serialize_submissions(db, [sub])[0]


@router.post("/reviews/{submission_id}/request-changes", response_model=ReviewSubmissionSummaryOut)
def request_changes_on_submission(
    submission_id: uuid.UUID,
    body: ReviewRequestChangesRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    sub = assert_mentor_submission_access(db, submission_id, current_user)
    if sub.status == "approved":
        raise HTTPException(status_code=400, detail="Cannot request changes on an already approved submission")

    sub.status = "changes_requested"
    sub.overall_feedback = body.overall_feedback.strip()
    cleaned_rubric, final_rating = compute_rubric_rating(body.rubric_scores, body.rating)
    if cleaned_rubric is not None:
        sub.rubric_scores = cleaned_rubric
    if final_rating is not None:
        sub.rating = final_rating
    sub.decided_at = datetime.now(timezone.utc)

    record_review_event(
        db,
        submission_id=sub.id,
        actor_id=current_user.id,
        event="changes_requested",
        payload={"rating": sub.rating, "rubric_scores": sub.rubric_scores, "overall_feedback": sub.overall_feedback},
    )
    course = db.get(Course, sub.course_id)
    push_notification(
        db,
        user_id=sub.faculty_id,
        submission_id=sub.id,
        title=f"Changes Requested: {course.course_code or course.course_name if course else 'Course'}",
        description=f"{current_user.full_name} requested changes on v{sub.version_no}: {sub.overall_feedback[:120]}",
        variant="warning",
        link=f"/send-for-review?submission={sub.id}",
    )
    db.commit()
    db.refresh(sub)
    return _serialize_submissions(db, [sub])[0]


@router.post("/reviews/{submission_id}/approve", response_model=ReviewSubmissionSummaryOut)
def approve_submission(
    submission_id: uuid.UUID,
    body: ReviewApproveRequest = ReviewApproveRequest(),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    sub = assert_mentor_submission_access(db, submission_id, current_user)
    sub.status = "approved"
    if body.overall_feedback and body.overall_feedback.strip():
        sub.overall_feedback = body.overall_feedback.strip()
    cleaned_rubric, final_rating = compute_rubric_rating(body.rubric_scores, body.rating)
    if cleaned_rubric is not None:
        sub.rubric_scores = cleaned_rubric
    if final_rating is not None:
        sub.rating = final_rating
    sub.decided_at = datetime.now(timezone.utc)

    record_review_event(
        db,
        submission_id=sub.id,
        actor_id=current_user.id,
        event="approved",
        payload={"rating": sub.rating, "rubric_scores": sub.rubric_scores, "overall_feedback": sub.overall_feedback},
    )
    course = db.get(Course, sub.course_id)
    push_notification(
        db,
        user_id=sub.faculty_id,
        submission_id=sub.id,
        title=f"Mentor Approved: {course.course_code or course.course_name if course else 'Course'}",
        description=f"{current_user.full_name} approved {sub.document_type.upper()} v{sub.version_no}.",
        variant="success",
        link=f"/send-for-review?submission={sub.id}",
    )
    db.commit()
    db.refresh(sub)
    return _serialize_submissions(db, [sub])[0]


# =========================================================================
# Notification Bell Endpoints (User-scoped)
# =========================================================================

@router.get("/notifications", response_model=List[NotificationOut])
def list_my_notifications(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = (
        db.query(Notification)
        .filter(Notification.user_id == current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(40)
        .all()
    )
    return [
        NotificationOut(
            id=n.id,
            submission_id=n.submission_id,
            title=n.title,
            description=n.description,
            variant=n.variant,
            link=n.link,
            read=bool(n.read),
            created_at=n.created_at,
        )
        for n in rows
    ]


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    n = db.get(Notification, notification_id)
    if not n or n.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Notification not found")
    n.read = not bool(n.read)
    db.commit()
    return {"id": str(n.id), "read": n.read}


@router.post("/notifications/read-all")
def mark_all_notifications_read(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    db.query(Notification).filter(Notification.user_id == current_user.id, Notification.read == False).update({"read": True})  # noqa: E712
    db.commit()
    return {"status": "ok"}


# =========================================================================
# Dedicated Cluster Mentor Portal Endpoints (Strictly Mentor Role Required)
# =========================================================================

@router.get("/mentor/overview")
def get_mentor_overview_endpoint(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.services.mentor_analytics_service import compute_mentor_overview

    return compute_mentor_overview(db, current_user)


@router.get("/mentor/queue")
def get_mentor_queue_endpoint(
    cluster_id: Optional[uuid.UUID] = None,
    course_id: Optional[uuid.UUID] = None,
    document_type: Optional[str] = None,
    status: Optional[str] = None,
    faculty_id: Optional[uuid.UUID] = None,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.services.mentor_analytics_service import compute_mentor_queue

    return compute_mentor_queue(
        db,
        current_user,
        cluster_id=cluster_id,
        course_id=course_id,
        document_type=document_type,
        status=status,
        faculty_id=faculty_id,
        search=search,
    )


@router.get("/mentor/clusters-matrix")
def get_mentor_clusters_matrix_endpoint(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.services.mentor_analytics_service import compute_clusters_matrix

    return compute_clusters_matrix(db, current_user)


@router.get("/mentor/submissions/{submission_id}/pre-review-checks")
def get_mentor_pre_review_checks_endpoint(
    submission_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.services.mentor_analytics_service import compute_pre_review_checks

    return compute_pre_review_checks(db, submission_id, current_user)


@router.get("/mentor/insights")
def get_mentor_insights_endpoint(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.services.mentor_analytics_service import compute_mentor_insights

    return compute_mentor_insights(db, current_user)


@router.get("/mentor/history")
def get_mentor_history_endpoint(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.services.mentor_analytics_service import compute_mentor_history

    return compute_mentor_history(db, current_user)


@router.post("/mentor/reports/job/{submission_id}")
def start_mentor_report_job_endpoint(
    submission_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.services.mentor_analytics_service import (
        assert_is_cluster_mentor,
        start_report_generation_job,
    )

    assert_is_cluster_mentor(db, current_user)
    assert_mentor_submission_access(db, submission_id, current_user)
    return start_report_generation_job(submission_id, current_user.id).to_dict()


@router.get("/mentor/reports/jobs/{job_id}")
def poll_mentor_report_job_endpoint(
    job_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.services.mentor_analytics_service import (
        assert_is_cluster_mentor,
        get_report_generation_job,
    )

    assert_is_cluster_mentor(db, current_user)
    job = get_report_generation_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Report job not found")
    return job.to_dict()


@router.get("/mentor/submissions/{submission_id}/report-docx")
def download_mentor_review_report_endpoint(
    submission_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    from app.services.mentor_analytics_service import (
        assert_is_cluster_mentor,
        generate_review_report_docx,
    )

    assert_is_cluster_mentor(db, current_user)
    path, filename = generate_review_report_docx(db, submission_id, current_user)
    return FileResponse(
        str(path),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=filename,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
