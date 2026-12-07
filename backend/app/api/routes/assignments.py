"""
Assignment Generator API routes (Phase 1 + Phase 2).

Endpoints mounted under /api/assignments:
  GET    /courses/{course_id}/info                  Auto-fetch course, COs/LOs, resources & ISA defaults
  POST   /batches                                   Create anonymous cohort batch + division student slots
  GET    /batches                                   List current faculty user's assignment batches
  GET    /batches/{batch_id}                        Get batch detail, divisions & student slots
  DELETE /batches/{batch_id}                        Delete an owned batch

Phase 2 endpoints (Personalisation Engine):
  POST   /batches/{batch_id}/design                 Run Design Step (1 LLM call + code validation, bg job or sync)
  POST   /batches/{batch_id}/allocate               Run Allocator + max-3-round extension + Fairness Validator
  POST   /batches/{batch_id}/run                    Run full Phase 2 pipeline (Analyse -> Design -> Allocate -> Validate)
  GET    /batches/{batch_id}/job-status             Poll Phase 2 progress + stuck-job watchdog
  GET    /batches/{batch_id}/bank                   Paginated, filtered & searchable Personalisation Bank
  POST   /batches/{batch_id}/items/{item_id}/regenerate  Regenerate ONE student's unused equivalent-tier tuple

Phase 3+ Stubs (return HTTP 501 explicitly until Phase 3 implementation):
  POST   /batches/{batch_id}/generate
  GET    /batches/{batch_id}/download-zip
  GET    /batches/{batch_id}/download-excel
  GET    /items/{item_id}/pdf
"""

from __future__ import annotations

import math
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.assignment import AssignmentBatch, AssignmentDivision, AssignmentItem
from app.models.course import Course
from app.models.user import User
from app.schemas.assignment import (
    AllocateBatchRequest,
    AssignmentBatchCreateRequest,
    AssignmentBatchDetailResponse,
    AssignmentBatchListItemResponse,
    AssignmentItemResponse,
    AssignmentJobStatusResponse,
    BankDimensionHeader,
    BankRowResponse,
    CourseAssignmentSummaryResponse,
    DesignStepRequest,
    PersonalisationBankResponse,
    SingleStudentRegenerateResponse,
)
from app.services.assignment_allocation_service import (
    AllocationExecutionError,
    regenerate_single_student,
)
from app.services.assignment_allocator import CapacityExceededError
from app.services.assignment_batch_service import (
    build_course_assignment_summary,
    create_assignment_batch,
    get_owned_batch,
    get_owned_course_for_assignment,
    render_batch_documents_stub,
    render_item_pdf_stub,
    require_faculty_role,
)
from app.services.assignment_job_service import (
    enqueue_assignment_job,
    execute_assignment_job_sync,
    get_assignment_job_status,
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
        design_version=int(batch.design_version or 0),
        total_students=batch.total_students,
        divisions=list(batch.divisions or []),
        created_at=batch.created_at,
    )


def _serialize_batch_detail(batch: AssignmentBatch, course: Course | None, *, include_items: bool = True) -> AssignmentBatchDetailResponse:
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
        design_version=int(batch.design_version or 0),
        total_students=batch.total_students,
        divisions=list(batch.divisions or []),
        items=list(batch.items or []) if include_items else [],
        allocator_stats=batch.allocator_stats,
        design_json=batch.design_json,
        validation_report=batch.validation_report,
        error=batch.error,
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
    return _serialize_batch_detail(batch, course, include_items=True)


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
    include_items: bool = Query(default=True),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    require_faculty_role(db, user)
    q = db.query(AssignmentBatch).options(joinedload(AssignmentBatch.divisions))
    if include_items:
        q = q.options(joinedload(AssignmentBatch.items))
    batch = q.filter(AssignmentBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="Assignment batch not found")
    if batch.user_id != user.id:
        raise HTTPException(status_code=403, detail="You do not own this assignment batch.")

    course = db.get(Course, batch.course_id)
    return _serialize_batch_detail(batch, course, include_items=include_items)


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
# Phase 2 Endpoints: Design, Allocation, Fairness, Regeneration & Bank
# ---------------------------------------------------------------------------


def _assert_confirm_if_allocated_or_designed(db: Session, batch: AssignmentBatch, body: DesignStepRequest) -> None:
    has_existing = bool(batch.design_json) or int(batch.design_version or 0) > 0
    has_alloc = (
        db.query(AssignmentItem)
        .filter(AssignmentItem.batch_id == batch.id, AssignmentItem.tuple_json.isnot(None))
        .first()
        is not None
    )
    if (has_existing or has_alloc) and not body.confirm_invalidate:
        raise HTTPException(
            status_code=409,
            detail=(
                "Regenerating the assignment design will invalidate existing allocations for this batch. "
                "Pass confirm_invalidate=true to proceed."
            ),
        )


@router.post("/batches/{batch_id}/design", response_model=AssignmentJobStatusResponse)
def start_design_step(
    batch_id: uuid.UUID,
    body: Optional[DesignStepRequest] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    batch = get_owned_batch(db, batch_id, user)
    req = body or DesignStepRequest()
    _assert_confirm_if_allocated_or_designed(db, batch, req)

    if req.sync:
        info = execute_assignment_job_sync(str(batch.id), mode="design")
    else:
        info = enqueue_assignment_job(db, batch, mode="design")
    return AssignmentJobStatusResponse(
        job_id=info.job_id,
        batch_id=batch.id,
        mode=info.mode,
        status=info.status,
        step=info.step,
        progress=info.progress,
        current_message=info.current_message,
        batch_status=info.batch_status,
        error=info.error,
    )


@router.post("/batches/{batch_id}/allocate", response_model=AssignmentJobStatusResponse)
def start_allocation_step(
    batch_id: uuid.UUID,
    body: Optional[AllocateBatchRequest] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    batch = get_owned_batch(db, batch_id, user)
    if not isinstance(batch.design_json, dict) or not batch.design_json.get("dimensions"):
        raise HTTPException(
            status_code=400,
            detail="Batch design must be generated and validated before running allocation.",
        )

    req = body or AllocateBatchRequest()
    if req.sync:
        info = execute_assignment_job_sync(str(batch.id), mode="allocate")
    else:
        info = enqueue_assignment_job(db, batch, mode="allocate")

    return AssignmentJobStatusResponse(
        job_id=info.job_id,
        batch_id=batch.id,
        mode=info.mode,
        status=info.status,
        step=info.step,
        progress=info.progress,
        current_message=info.current_message,
        batch_status=info.batch_status,
        error=info.error,
    )


@router.post("/batches/{batch_id}/run", response_model=AssignmentJobStatusResponse)
def run_full_phase2_pipeline(
    batch_id: uuid.UUID,
    body: Optional[DesignStepRequest] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Execute Analysing syllabus -> Designing -> Allocating -> Validating as a background job (or sync)."""
    batch = get_owned_batch(db, batch_id, user)
    req = body or DesignStepRequest()
    _assert_confirm_if_allocated_or_designed(db, batch, req)

    if req.sync:
        info = execute_assignment_job_sync(str(batch.id), mode="full_phase2")
    else:
        info = enqueue_assignment_job(db, batch, mode="full_phase2")

    return AssignmentJobStatusResponse(
        job_id=info.job_id,
        batch_id=batch.id,
        mode=info.mode,
        status=info.status,
        step=info.step,
        progress=info.progress,
        current_message=info.current_message,
        batch_status=info.batch_status,
        error=info.error,
    )


@router.get("/batches/{batch_id}/job-status", response_model=AssignmentJobStatusResponse)
def poll_assignment_job_status(
    batch_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    batch = get_owned_batch(db, batch_id, user)
    info = get_assignment_job_status(db, batch)
    return AssignmentJobStatusResponse(
        job_id=info.job_id,
        batch_id=batch.id,
        mode=info.mode,
        status=info.status,
        step=info.step,
        progress=info.progress,
        current_message=info.current_message,
        batch_status=info.batch_status,
        error=info.error,
    )


@router.get("/batches/{batch_id}/bank", response_model=PersonalisationBankResponse)
def get_personalisation_bank(
    batch_id: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    division: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Server-side paginated, searchable & division-filtered Personalisation Bank."""
    batch = get_owned_batch(db, batch_id, user)
    divisions = (
        db.query(AssignmentDivision)
        .filter(AssignmentDivision.batch_id == batch.id)
        .order_by(AssignmentDivision.division_index.asc())
        .all()
    )
    div_name_by_id = {d.id: d.division_name for d in divisions}

    q = db.query(AssignmentItem).filter(AssignmentItem.batch_id == batch.id)
    if division:
        div_filter = division.strip()
        matched_div_id: Optional[uuid.UUID] = None
        for d in divisions:
            if str(d.id) == div_filter or d.division_name.lower() == div_filter.lower():
                matched_div_id = d.id
                break
        if matched_div_id is None:
            return PersonalisationBankResponse(
                batch_id=batch.id,
                batch_status=batch.status,
                status_label="Allocation ready" if batch.status == "allocation_ready" else batch.status,
                total_students=batch.total_students,
                filtered_total=0,
                page=page,
                page_size=page_size,
                total_pages=1,
                divisions=divisions,
                dimensions=[],
                capacity=int((batch.design_json or {}).get("combinatorial_capacity") or 0),
                extensions_applied=list((batch.design_json or {}).get("extensions_applied") or []),
                validation_report=batch.validation_report,
                rows=[],
            )
        q = q.filter(AssignmentItem.division_id == matched_div_id)

    all_div_items = q.order_by(AssignmentItem.global_index.asc()).all()

    if search and search.strip():
        needle = search.strip().lower()
        filtered_items = [
            it
            for it in all_div_items
            if needle in it.student_identifier.lower()
            or needle in div_name_by_id.get(it.division_id, "").lower()
            or any(needle in str(val).lower() for val in (it.tuple_json or {}).values())
        ]
    else:
        filtered_items = all_div_items

    filtered_total = len(filtered_items)
    total_pages = max(1, math.ceil(filtered_total / page_size)) if filtered_total else 1
    safe_page = min(page, total_pages)
    start = (safe_page - 1) * page_size
    page_items = filtered_items[start : start + page_size]

    design = batch.design_json if isinstance(batch.design_json, dict) else {}
    dim_headers = [
        BankDimensionHeader(
            name=str(d.get("name") or ""),
            kind=str(d.get("kind") or "llm"),
            values_count=len(d.get("values") or []),
        )
        for d in (design.get("dimensions") or [])
        if isinstance(d, dict)
    ]

    rows = [
        BankRowResponse(
            item_id=it.id,
            global_index=it.global_index,
            division_id=it.division_id,
            division_name=div_name_by_id.get(it.division_id, ""),
            division_student_index=it.division_student_index,
            student_identifier=it.student_identifier,
            current_version=it.current_version,
            status=it.status,
            difficulty_tier=it.difficulty_tier,
            tuple_values=dict(it.tuple_json or {}),
        )
        for it in page_items
    ]

    status_label = (
        "Allocation ready"
        if batch.status == "allocation_ready"
        else ("Validation failed" if batch.status == "allocation_failed" else batch.status)
    )

    return PersonalisationBankResponse(
        batch_id=batch.id,
        batch_status=batch.status,
        status_label=status_label,
        total_students=batch.total_students,
        filtered_total=filtered_total,
        page=safe_page,
        page_size=page_size,
        total_pages=total_pages,
        divisions=divisions,
        dimensions=dim_headers,
        capacity=int(design.get("combinatorial_capacity") or 0),
        extensions_applied=list(design.get("extensions_applied") or []),
        validation_report=batch.validation_report,
        rows=rows,
    )


@router.post("/batches/{batch_id}/items/{item_id}/regenerate", response_model=SingleStudentRegenerateResponse)
def regenerate_student_item(
    batch_id: uuid.UUID,
    item_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    batch = get_owned_batch(db, batch_id, user)
    try:
        updated_batch, updated_item = regenerate_single_student(db, batch, item_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CapacityExceededError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except AllocationExecutionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return SingleStudentRegenerateResponse(
        batch_id=updated_batch.id,
        batch_status=updated_batch.status,
        item=AssignmentItemResponse.model_validate(updated_item),
        validation_report=updated_batch.validation_report,
    )


# ---------------------------------------------------------------------------
# Phase 3+ Stub Endpoints (Documents, ZIP, Excel, PDF)
# ---------------------------------------------------------------------------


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
    raise HTTPException(status_code=501, detail="Phase 3: Batch ZIP download is not implemented yet.")


@router.get("/batches/{batch_id}/download-excel")
def stub_download_excel(
    batch_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _ = get_owned_batch(db, batch_id, user)
    raise HTTPException(status_code=501, detail="Phase 3: Teacher Excel bank export is not implemented yet.")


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
