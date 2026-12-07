"""
Assignment Generator API routes (Phase 1).

Endpoints mounted under /api/assignments:
  GET  /courses/{course_id}/info       Auto-fetch course, COs/LOs, resources & ISA defaults
  POST /batches                        Create anonymous cohort batch + division student slots
  GET  /batches                        List current faculty user's assignment batches
  GET  /batches/{batch_id}             Get batch detail, divisions & student slots
  DELETE /batches/{batch_id}           Delete an owned batch

Phase 2+ Stubs (return HTTP 501 explicitly until Phase 2 implementation):
  POST /batches/{batch_id}/design
  POST /batches/{batch_id}/allocate
  POST /batches/{batch_id}/generate
  GET  /batches/{batch_id}/download-zip
  GET  /batches/{batch_id}/download-excel
  GET  /items/{item_id}/pdf
"""

from __future__ import annotations

import uuid
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.assignment import AssignmentBatch, AssignmentItem
from app.models.course import Course
from app.models.user import User
from app.schemas.assignment import (
    AssignmentBatchCreateRequest,
    AssignmentBatchDetailResponse,
    AssignmentBatchListItemResponse,
    CourseAssignmentSummaryResponse,
)
from app.services.assignment_batch_service import (
    build_course_assignment_summary,
    create_assignment_batch,
    get_owned_batch,
    get_owned_course_for_assignment,
    render_batch_documents_stub,
    render_item_pdf_stub,
    require_faculty_role,
    run_design_step_stub,
)

router = APIRouter(prefix="/assignments", tags=["assignments"])


def _serialize_batch_list_item(batch: AssignmentBatch, course: Course | None) -> AssignmentBatchListItemResponse:
    return AssignmentBatchListItemResponse(
        id=batch.id,
        course_id=batch.course_id,
        course_code=(course.course_code or "") if course else "",
        course_name=(course.course_name or "") if course else "",
        title=batch.title,
        assignment_type=batch.assignment_type,
        module_scope=batch.module_scope,
        co_target=batch.co_target,
        mode=batch.mode,
        total_marks=batch.total_marks,
        marks_suggested=bool(batch.marks_suggested),
        marks_source=batch.marks_source,
        duration=batch.duration,
        issue_date=batch.issue_date,
        deadline_date=batch.deadline_date,
        allocator_seed=batch.allocator_seed,
        status=batch.status,
        total_students=batch.total_students,
        divisions=list(batch.divisions or []),
        created_at=batch.created_at,
    )


@router.get("/courses/{course_id}/info", response_model=CourseAssignmentSummaryResponse)
def get_course_assignment_info(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = get_owned_course_for_assignment(db, course_id, user)
    return build_course_assignment_summary(db, course)


@router.post("/batches", response_model=AssignmentBatchDetailResponse, status_code=201)
def create_batch(
    body: AssignmentBatchCreateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    batch, course = create_assignment_batch(db, user, body)
    return AssignmentBatchDetailResponse(
        id=batch.id,
        course_id=batch.course_id,
        course_code=course.course_code or "",
        course_name=course.course_name or "",
        title=batch.title,
        assignment_type=batch.assignment_type,
        module_scope=batch.module_scope,
        co_target=batch.co_target,
        mode=batch.mode,
        total_marks=batch.total_marks,
        marks_suggested=bool(batch.marks_suggested),
        marks_source=batch.marks_source,
        duration=batch.duration,
        issue_date=batch.issue_date,
        deadline_date=batch.deadline_date,
        allocator_seed=batch.allocator_seed,
        status=batch.status,
        total_students=batch.total_students,
        divisions=list(batch.divisions or []),
        items=list(batch.items or []),
        allocator_stats=batch.allocator_stats,
        design_json=batch.design_json,
        error=batch.error,
        created_at=batch.created_at,
    )


@router.get("/batches", response_model=List[AssignmentBatchListItemResponse])
def list_batches(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    require_faculty_role(db, user)
    batches = (
        db.query(AssignmentBatch)
        .options(joinedload(AssignmentBatch.divisions))
        .filter(AssignmentBatch.user_id == user.id)
        .order_by(AssignmentBatch.created_at.desc())
        .all()
    )
    course_ids = {b.course_id for b in batches}
    course_map = (
        {c.id: c for c in db.query(Course).filter(Course.id.in_(course_ids)).all()}
        if course_ids
        else {}
    )
    return [_serialize_batch_list_item(b, course_map.get(b.course_id)) for b in batches]


@router.get("/batches/{batch_id}", response_model=AssignmentBatchDetailResponse)
def get_batch_detail(
    batch_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    require_faculty_role(db, user)
    batch = (
        db.query(AssignmentBatch)
        .options(
            joinedload(AssignmentBatch.divisions),
            joinedload(AssignmentBatch.items),
        )
        .filter(AssignmentBatch.id == batch_id)
        .first()
    )
    if not batch:
        raise HTTPException(status_code=404, detail="Assignment batch not found")
    if batch.user_id != user.id:
        raise HTTPException(status_code=403, detail="You do not own this assignment batch.")

    course = db.get(Course, batch.course_id)
    return AssignmentBatchDetailResponse(
        id=batch.id,
        course_id=batch.course_id,
        course_code=(course.course_code or "") if course else "",
        course_name=(course.course_name or "") if course else "",
        title=batch.title,
        assignment_type=batch.assignment_type,
        module_scope=batch.module_scope,
        co_target=batch.co_target,
        mode=batch.mode,
        total_marks=batch.total_marks,
        marks_suggested=bool(batch.marks_suggested),
        marks_source=batch.marks_source,
        duration=batch.duration,
        issue_date=batch.issue_date,
        deadline_date=batch.deadline_date,
        allocator_seed=batch.allocator_seed,
        status=batch.status,
        total_students=batch.total_students,
        divisions=list(batch.divisions or []),
        items=list(batch.items or []),
        allocator_stats=batch.allocator_stats,
        design_json=batch.design_json,
        error=batch.error,
        created_at=batch.created_at,
    )


@router.delete("/batches/{batch_id}", status_code=204)
def delete_batch(
    batch_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    batch = get_owned_batch(db, batch_id, user)
    db.delete(batch)
    db.commit()
    return None


# ---------------------------------------------------------------------------
# Phase 2+ Stub Endpoints
# ---------------------------------------------------------------------------


@router.post("/batches/{batch_id}/design")
def stub_design_step(
    batch_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    batch = get_owned_batch(db, batch_id, user)
    try:
        run_design_step_stub(batch.id)
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc


@router.post("/batches/{batch_id}/allocate")
def stub_allocate_batch(
    batch_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _ = get_owned_batch(db, batch_id, user)
    raise HTTPException(
        status_code=501,
        detail="Phase 2: Batch tuple persistence after Design Step is not wired yet (pure allocator engine is available).",
    )


@router.post("/batches/{batch_id}/generate")
def stub_generate_documents(
    batch_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    batch = get_owned_batch(db, batch_id, user)
    try:
        render_batch_documents_stub(batch.id)
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc


@router.get("/batches/{batch_id}/download-zip")
def stub_download_zip(
    batch_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _ = get_owned_batch(db, batch_id, user)
    raise HTTPException(status_code=501, detail="Phase 2: Batch ZIP download is not implemented yet.")


@router.get("/batches/{batch_id}/download-excel")
def stub_download_excel(
    batch_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _ = get_owned_batch(db, batch_id, user)
    raise HTTPException(status_code=501, detail="Phase 2: Teacher Excel bank export is not implemented yet.")


@router.get("/items/{item_id}/pdf")
def stub_download_item_pdf(
    item_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    require_faculty_role(db, user)
    item = db.get(AssignmentItem, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Assignment item not found")
    _ = get_owned_batch(db, item.batch_id, user)
    try:
        render_item_pdf_stub(item.id)
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc
