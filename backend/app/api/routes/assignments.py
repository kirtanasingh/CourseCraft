"""
Assignment Generator API routes (Phase 1 + Phase 2 + Phase 3).

Endpoints mounted under /api/assignments:
  GET    /courses/{course_id}/info                  Auto-fetch course, COs/LOs, resources & ISA defaults
  POST   /batches                                   Create anonymous cohort batch + division student slots
  GET    /batches                                   List current faculty user's assignment batches
  GET    /batches/{batch_id}                        Get batch detail, divisions & student slots
  DELETE /batches/{batch_id}                        Delete an owned batch

Phase 2 endpoints (Personalisation Engine):
  POST   /batches/{batch_id}/design                 Run Design Step (1 LLM call + code validation, bg job or sync)
  POST   /batches/{batch_id}/allocate               Run Allocator + max-3-round extension + Fairness Validator
  POST   /batches/{batch_id}/run                    Run Phase 2 pipeline (Analyse -> Design -> Allocate -> Validate)

Phase 3 endpoints (Per-Student Grounded Content):
  POST   /batches/{batch_id}/generate               Generate per-student scenarios/tasks (async job or sync)
  POST   /batches/{batch_id}/regenerate-failed      Retry ONLY failed/missing student assignments cleanly
  GET    /batches/{batch_id}/job-status             Poll Phase 2/3 job progress + live counters + stuck-job watchdog
  GET    /batches/{batch_id}/bank                   Paginated, filtered & searchable Personalisation Bank + Content Status
  GET    /batches/{batch_id}/items/{item_id}        Full preview for ONE student + version history selector
  POST   /batches/{batch_id}/items/{item_id}/regenerate  Regenerate ONE student (variation_only | content_only | variation_and_content)

Phase 4 Export Endpoints (DOCX, ZIP, Excel, on-demand PDF & validation):
  POST   /batches/{batch_id}/export                     Build & validate export bundle (sync or async job)
  GET    /batches/{batch_id}/download-zip               Download Batch ZIP or Division ZIP (streamed FileResponse)
  GET    /batches/{batch_id}/download-excel             Download Personalisation Bank Excel (3 sheets)
  GET    /batches/{batch_id}/items/{item_id}/docx       Download ONE student's DOCX (?version=N supported)
  GET    /batches/{batch_id}/items/{item_id}/pdf        Download ONE student's PDF on demand (?version=N supported)
  GET    /items/{item_id}/docx                          Alias for per-student DOCX (?version=N)
  GET    /items/{item_id}/pdf                           Alias for per-student PDF (?version=N)
  POST   /batches/{batch_id}/divisions/{division_index}/download-pdf-zip  Slow job for division PDFs
"""

from __future__ import annotations

import math
import secrets
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.assignment import (
    AssignmentBatch,
    AssignmentDivision,
    AssignmentItem,
    AssignmentItemVersion,
)
from app.models.course import Course
from app.models.user import User
from app.schemas.assignment import (
    AllocateBatchRequest,
    AssignmentBatchCreateRequest,
    AssignmentBatchDetailResponse,
    AssignmentBatchListItemResponse,
    AssignmentItemPreviewResponse,
    AssignmentItemResponse,
    AssignmentJobStatusResponse,
    BankDimensionHeader,
    BankRowResponse,
    CourseAssignmentSummaryResponse,
    DesignStepRequest,
    GenerateContentRequest,
    ItemVersionDetailResponse,
    PersonalisationBankResponse,
    RegenerateItemRequest,
    RetryBatchRequest,
    SingleStudentRegenerateResponse,
)
from app.services.assignment_allocation_service import (
    AllocationExecutionError,
    regenerate_single_student,
)
from app.services.assignment_allocator import CapacityExceededError, classify_assignment_error
from app.services.assignment_batch_service import (
    build_course_assignment_summary,
    create_assignment_batch,
    get_owned_batch,
    get_owned_course_for_assignment,
    require_faculty_role,
)
from app.services.assignment_content_service import regenerate_single_student_content_action
from app.services.assignment_export_service import (
    ExportNotReadyError,
    ExportValidationError,
    PdfConverterUnavailableError,
    PdfRenderTimeoutError,
    build_batch_export_bundle,
    get_or_render_student_docx_path,
    get_or_render_student_pdf_path,
    zip_arcname_for_item,
)
from app.services.assignment_job_service import (
    enqueue_assignment_job,
    execute_assignment_job_sync,
    get_assignment_job_status,
)

router = APIRouter(prefix="/assignments", tags=["assignments"])


def _status_display_label(status: str, batch: Optional[AssignmentBatch] = None) -> str:
    if status == "assignments_ready":
        return "Assignments ready"
    if status == "assignments_partial":
        cnt = (batch.content_progress or {}) if batch else {}
        ready_n = cnt.get("ready", 0)
        att_n = cnt.get("needs_attention", 0)
        failed_n = cnt.get("failed", 0)
        tot_n = cnt.get("total", getattr(batch, "total_students", 0))
        return f"{ready_n}/{tot_n} ready, {att_n} needs_attention, {failed_n} failed"
    if status == "content_failed":
        return "Content generation failed"
    if status == "writing_assignments":
        cnt = (batch.content_progress or {}) if batch else {}
        return f"Writing assignments ({cnt.get('ready', 0)}/{getattr(batch, 'total_students', 0)})"
    if status == "allocation_ready":
        return "Allocation ready"
    if status == "allocation_failed":
        return "Validation failed"
    if status == "design_failed":
        return "Design failed"
    return status


def _serialize_item(it: AssignmentItem) -> AssignmentItemResponse:
    return AssignmentItemResponse(
        id=it.id,
        division_id=it.division_id,
        global_index=it.global_index,
        division_student_index=it.division_student_index,
        student_identifier=it.student_identifier,
        tuple_json=it.tuple_json,
        tuple_hash=it.tuple_hash,
        difficulty_tier=it.difficulty_tier,
        current_version=it.current_version,
        status=it.status,
        error=it.error,
        has_content=bool(it.content_json),
        scenario_text=it.scenario_text,
    )


def _resolve_batch_error_fields(batch: AssignmentBatch) -> tuple[Optional[str], Optional[str], Optional[str]]:
    raw_err = batch.technical_detail or batch.error
    is_failed = str(batch.status or "").endswith("_failed")
    if not is_failed and not raw_err and not batch.error_code and not batch.user_message:
        return None, None, None
    if batch.error_code and batch.user_message:
        return batch.error_code, batch.user_message, raw_err
    err_code, user_msg, tech_detail = classify_assignment_error(
        raw_err or "Job failed.",
        batch_status=str(batch.status or ""),
    )
    return (batch.error_code or err_code), (batch.user_message or user_msg), (raw_err or tech_detail)


def _serialize_batch_list_item(batch: AssignmentBatch, course: Course | None) -> AssignmentBatchListItemResponse:
    err_code, user_msg, _ = _resolve_batch_error_fields(batch)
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
        error_code=err_code,
        user_message=user_msg,
        created_at=batch.created_at,
    )


def _serialize_batch_detail(batch: AssignmentBatch, course: Course | None, *, include_items: bool = True) -> AssignmentBatchDetailResponse:
    err_code, user_msg, tech_detail = _resolve_batch_error_fields(batch)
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
        items=[_serialize_item(it) for it in (batch.items or [])] if include_items else [],
        allocator_stats=batch.allocator_stats,
        design_json=batch.design_json,
        validation_report=batch.validation_report,
        content_validation_report=batch.content_validation_report,
        content_progress=batch.content_progress,
        export_validation_report=batch.export_validation_report,
        export_metadata=batch.export_metadata,
        error=batch.error,
        error_code=err_code,
        user_message=user_msg,
        technical_detail=tech_detail,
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
    import shutil
    from app.core.paths import EXPORTS_DIR

    batch = get_owned_batch(db, batch_id, user)
    shutil.rmtree(EXPORTS_DIR / "assign_cache" / str(batch.id), ignore_errors=True)
    db.delete(batch)
    db.commit()
    return None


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


def _to_job_response(info: Any, batch_uuid: uuid.UUID) -> AssignmentJobStatusResponse:
    return AssignmentJobStatusResponse(
        job_id=info.job_id,
        batch_id=batch_uuid,
        mode=info.mode,
        status=info.status,
        step=info.step,
        progress=info.progress,
        current_message=info.current_message,
        batch_status=info.batch_status,
        counters=info.counters,
        error=info.error,
        error_code=getattr(info, "error_code", None),
        user_message=getattr(info, "user_message", None),
        technical_detail=getattr(info, "technical_detail", None),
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

    info = execute_assignment_job_sync(str(batch.id), mode="design") if req.sync else enqueue_assignment_job(db, batch, mode="design")
    return _to_job_response(info, batch.id)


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
    info = execute_assignment_job_sync(str(batch.id), mode="allocate") if req.sync else enqueue_assignment_job(db, batch, mode="allocate")
    return _to_job_response(info, batch.id)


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

    info = execute_assignment_job_sync(str(batch.id), mode="full_phase2") if req.sync else enqueue_assignment_job(db, batch, mode="full_phase2")
    return _to_job_response(info, batch.id)


@router.post("/batches/{batch_id}/run-all", response_model=AssignmentJobStatusResponse)
def run_complete_assignment_pipeline(
    batch_id: uuid.UUID,
    body: Optional[DesignStepRequest] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """One-click end-to-end pipeline: Planning -> Different Versions -> Writing -> Quality Checks -> Preparing Downloads."""
    batch = get_owned_batch(db, batch_id, user)
    req = body or DesignStepRequest()
    _assert_confirm_if_allocated_or_designed(db, batch, req)

    info = execute_assignment_job_sync(str(batch.id), mode="full_phase4") if req.sync else enqueue_assignment_job(db, batch, mode="full_phase4")
    return _to_job_response(info, batch.id)


@router.post("/batches/{batch_id}/retry", response_model=AssignmentJobStatusResponse)
def retry_failed_assignment_batch(
    batch_id: uuid.UUID,
    body: Optional[RetryBatchRequest] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    Fast retry endpoint: when stored `design_json` exists, reuses the saved design,
    skips the design LLM step completely, rotates `allocator_seed`, and reallocates cleanly
    in seconds (or continues to content/export when `continue_pipeline=true`).
    """
    batch = get_owned_batch(db, batch_id, user)
    req = body or RetryBatchRequest()

    has_saved_design = isinstance(batch.design_json, dict) and bool(batch.design_json.get("dimensions"))
    if has_saved_design:
        if batch.status == "content_failed":
            mode = "regenerate_failed"
        else:
            batch.allocator_seed = int(req.new_seed or (secrets.randbelow(2_147_483_646) + 1))
            mode = "allocate_to_export" if req.continue_pipeline else "allocate"
    else:
        mode = "full_phase4"

    batch.error = None
    batch.error_code = None
    batch.user_message = None
    batch.technical_detail = None
    db.commit()
    db.refresh(batch)

    info = execute_assignment_job_sync(str(batch.id), mode=mode) if req.sync else enqueue_assignment_job(db, batch, mode=mode)
    return _to_job_response(info, batch.id)


@router.post("/batches/{batch_id}/generate", response_model=AssignmentJobStatusResponse)
def start_phase3_content_generation(
    batch_id: uuid.UUID,
    body: Optional[GenerateContentRequest] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    Phase 3: Generate per-student assignment scenarios, tasks & sub-questions in batches.
    Runs `content` directly when allocations are ready, or `full_phase3` if design/allocation has not run yet.
    """
    batch = get_owned_batch(db, batch_id, user)
    req = body or GenerateContentRequest()

    has_alloc = (
        isinstance(batch.design_json, dict)
        and bool(batch.design_json.get("dimensions"))
        and db.query(AssignmentItem)
        .filter(AssignmentItem.batch_id == batch.id, AssignmentItem.tuple_json.is_(None))
        .first()
        is None
    )
    if has_alloc and not req.include_design_and_allocate:
        mode = "content"
    elif req.include_design_and_allocate:
        mode = "full_phase3"
    else:
        raise HTTPException(
            status_code=400,
            detail="Batch allocations are not complete. Run Phase 2 Design & Allocation first or pass include_design_and_allocate=true.",
        )

    info = execute_assignment_job_sync(str(batch.id), mode=mode) if req.sync else enqueue_assignment_job(db, batch, mode=mode)
    return _to_job_response(info, batch.id)


@router.post("/batches/{batch_id}/regenerate-failed", response_model=AssignmentJobStatusResponse)
def regenerate_failed_assignments(
    batch_id: uuid.UUID,
    body: Optional[AllocateBatchRequest] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Retry ONLY content_failed / unfinished students without touching finished students."""
    batch = get_owned_batch(db, batch_id, user)
    req = body or AllocateBatchRequest()
    info = (
        execute_assignment_job_sync(str(batch.id), mode="regenerate_failed")
        if req.sync
        else enqueue_assignment_job(db, batch, mode="regenerate_failed")
    )
    return _to_job_response(info, batch.id)


@router.get("/batches/{batch_id}/job-status", response_model=AssignmentJobStatusResponse)
def poll_assignment_job_status(
    batch_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    batch = get_owned_batch(db, batch_id, user)
    info = get_assignment_job_status(db, batch)
    return _to_job_response(info, batch.id)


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
    """Server-side paginated, searchable & division-filtered Personalisation Bank + Content status."""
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
                status_label=_status_display_label(batch.status, batch),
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
                content_validation_report=batch.content_validation_report,
                content_progress=batch.content_progress,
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

    rows: List[BankRowResponse] = []
    for it in page_items:
        cjson = it.content_json if isinstance(it.content_json, dict) else {}
        personal = cjson.get("personal") if isinstance(cjson.get("personal"), dict) else {}
        tot_hrs = personal.get("total_estimated_hours")
        scen_prev = (it.scenario_text or personal.get("scenario") or "")[:140] or None
        rows.append(
            BankRowResponse(
                item_id=it.id,
                global_index=it.global_index,
                division_id=it.division_id,
                division_name=div_name_by_id.get(it.division_id, ""),
                division_student_index=it.division_student_index,
                student_identifier=it.student_identifier,
                current_version=it.current_version,
                status=it.status,
                error=it.error,
                has_content=bool(it.content_json),
                total_estimated_hours=float(tot_hrs) if tot_hrs is not None else None,
                scenario_preview=scen_prev,
                difficulty_tier=it.difficulty_tier,
                tuple_values=dict(it.tuple_json or {}),
            )
        )

    return PersonalisationBankResponse(
        batch_id=batch.id,
        batch_status=batch.status,
        status_label=_status_display_label(batch.status, batch),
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
        content_validation_report=batch.content_validation_report,
        content_progress=batch.content_progress,
        rows=rows,
    )


@router.get("/batches/{batch_id}/items/{item_id}", response_model=AssignmentItemPreviewResponse)
def get_student_item_preview(
    batch_id: uuid.UUID,
    item_id: uuid.UUID,
    version: Optional[int] = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Return full assignment content + version history for ONE student preview drawer."""
    batch = get_owned_batch(db, batch_id, user)
    item = (
        db.query(AssignmentItem)
        .filter(AssignmentItem.id == item_id, AssignmentItem.batch_id == batch.id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Assignment item not found")
    div = db.get(AssignmentDivision, item.division_id)
    versions = (
        db.query(AssignmentItemVersion)
        .filter(AssignmentItemVersion.item_id == item.id)
        .order_by(AssignmentItemVersion.version.desc())
        .all()
    )
    selected_ver = version or int(item.current_version or 1)
    chosen_row = next((v for v in versions if v.version == selected_ver), None) or (versions[0] if versions else None)

    return AssignmentItemPreviewResponse(
        item_id=item.id,
        batch_id=batch.id,
        division_name=div.division_name if div else "",
        student_identifier=item.student_identifier,
        current_version=item.current_version,
        selected_version=chosen_row.version if chosen_row else item.current_version,
        status=item.status,
        error=item.error,
        tuple_json=chosen_row.tuple_json if (chosen_row and chosen_row.tuple_json) else item.tuple_json,
        difficulty_tier=chosen_row.difficulty_tier if (chosen_row and chosen_row.difficulty_tier is not None) else item.difficulty_tier,
        content=chosen_row.content if chosen_row else item.content_json,
        versions=[ItemVersionDetailResponse.model_validate(v) for v in versions],
    )


@router.post("/batches/{batch_id}/items/{item_id}/regenerate", response_model=SingleStudentRegenerateResponse)
def regenerate_student_item(
    batch_id: uuid.UUID,
    item_id: uuid.UUID,
    body: Optional[RegenerateItemRequest] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    batch = get_owned_batch(db, batch_id, user)
    req_mode = body.mode if body else "variation_only"

    try:
        if req_mode == "content_only":
            updated_batch, updated_item = regenerate_single_student_content_action(
                db, batch, item_id, change_variation=False
            )
        elif req_mode == "variation_and_content":
            updated_batch, updated_item = regenerate_single_student_content_action(
                db, batch, item_id, change_variation=True
            )
        else:
            updated_batch, updated_item = regenerate_single_student(db, batch, item_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except CapacityExceededError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (AllocationExecutionError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return SingleStudentRegenerateResponse(
        batch_id=updated_batch.id,
        batch_status=updated_batch.status,
        item=_serialize_item(updated_item),
        validation_report=updated_batch.validation_report,
        content_validation_report=updated_batch.content_validation_report,
    )


# ---------------------------------------------------------------------------
# Phase 4 Endpoints (DOCX, ZIP, Excel, On-Demand PDF, Export Validation)
# ---------------------------------------------------------------------------


class ExportBatchRequest(BaseModel):
    sync: bool = False
    partial: bool = False
    sheet_only: bool = False


class DivisionPdfZipRequest(BaseModel):
    sync: bool = False
    partial: bool = False


def _ensure_export_bundle(
    db: Session,
    batch: AssignmentBatch,
    *,
    partial: bool,
) -> Dict[str, Any]:
    meta = dict(batch.export_metadata or {})
    val = dict(batch.export_validation_report or {})
    same_mode = meta.get("is_partial") == partial or (
        not partial and batch.status == "assignments_ready" and meta.get("is_partial") is False
    )
    if (
        meta
        and same_mode
        and val.get("valid")
        and int(meta.get("design_version") or 0) == int(batch.design_version or 0)
        and meta.get("zip_path")
        and Path(str(meta["zip_path"])).exists()
        and meta.get("excel_path")
        and Path(str(meta["excel_path"])).exists()
    ):
        return meta
    return build_batch_export_bundle(db, batch=batch, partial=partial)


@router.post("/batches/{batch_id}/export", response_model=AssignmentJobStatusResponse)
def export_assignment_batch(
    batch_id: uuid.UUID,
    body: Optional[ExportBatchRequest] = Body(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Build & validate Batch ZIP + Division ZIPs + Excel + DAV-style Assignment Sheet (sync or async job)."""
    batch = get_owned_batch(db, batch_id, user)
    req = body or ExportBatchRequest()
    if req.sheet_only:
        if batch.status not in ("allocation_ready", "writing_assignments", "assignments_ready", "assignments_partial"):
            raise HTTPException(status_code=409, detail="Create assignments before generating the Assignment Sheet.")
        info = execute_assignment_job_sync(str(batch.id), mode="sheet") if req.sync else enqueue_assignment_job(db, batch, mode="sheet")
        return AssignmentJobStatusResponse(**info.to_dict())

    if batch.status not in ("assignments_ready", "assignments_partial"):
        raise HTTPException(status_code=409, detail="Generate assignments before exporting.")
    if batch.status == "assignments_partial" and not req.partial:
        raise HTTPException(
            status_code=409,
            detail="Batch is partial ('needs_attention' or failed items remain). Pass partial=true for a ready-only export.",
        )

    mode = "export_partial" if req.partial or batch.status == "assignments_partial" else "export"
    try:
        if req.sync:
            job = execute_assignment_job_sync(str(batch.id), mode=mode)
        else:
            job = enqueue_assignment_job(db, batch, mode=mode)
    except ExportNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ExportValidationError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return AssignmentJobStatusResponse(**job.to_dict())


@router.get("/batches/{batch_id}/download-sheet")
def download_assignment_sheet(
    batch_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Download the DAV-style class-wide Assignment Sheet DOCX (with full Personalisation Bank)."""
    from app.services.assignment_sheet_service import get_or_build_assignment_sheet

    batch = get_owned_batch(db, batch_id, user)
    if not isinstance(batch.design_json, dict):
        raise HTTPException(status_code=409, detail="Assignment plan must finish before downloading the Assignment Sheet.")
    try:
        res = get_or_build_assignment_sheet(db, batch=batch)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return FileResponse(
        path=str(res["sheet_path"]),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=str(res["sheet_download_name"]),
    )


@router.get("/batches/{batch_id}/download-zip")
def download_assignment_batch_zip(
    batch_id: uuid.UUID,
    partial: bool = Query(default=False),
    division_index: Optional[int] = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Download validated Batch ZIP (or Division ZIP when ?division_index=k) using streamed FileResponse."""
    batch = get_owned_batch(db, batch_id, user)
    try:
        meta = _ensure_export_bundle(db, batch, partial=partial)
    except ExportNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ExportValidationError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    if division_index is not None:
        div_entry = next(
            (d for d in (meta.get("divisions") or []) if int(d.get("division_index") or 0) == int(division_index)),
            None,
        )
        if not div_entry or not div_entry.get("path") or not Path(str(div_entry["path"])).exists():
            raise HTTPException(status_code=404, detail=f"Division {division_index} ZIP not found.")
        return FileResponse(
            path=str(div_entry["path"]),
            media_type="application/zip",
            filename=str(div_entry.get("filename") or f"Division_{division_index}_Assignments.zip"),
        )

    return FileResponse(
        path=str(meta["zip_path"]),
        media_type="application/zip",
        filename=str(meta.get("zip_filename") or "Assignment_Batch.zip"),
    )


@router.get("/batches/{batch_id}/download-excel")
def download_assignment_batch_excel(
    batch_id: uuid.UUID,
    partial: bool = Query(default=False),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Download the 3-sheet Excel Personalisation Bank."""
    batch = get_owned_batch(db, batch_id, user)
    try:
        meta = _ensure_export_bundle(db, batch, partial=partial)
    except ExportNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ExportValidationError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return FileResponse(
        path=str(meta["excel_path"]),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=str(meta.get("excel_filename") or "Personalisation_Bank.xlsx"),
    )


def _download_single_item_docx(
    *,
    db: Session,
    batch: AssignmentBatch,
    item: AssignmentItem,
    version: Optional[int],
) -> FileResponse:
    try:
        docx_path, ver_used, _ = get_or_render_student_docx_path(
            db,
            batch=batch,
            item=item,
            version_number=version,
        )
    except LookupError as exc:
        raise HTTPException(status_code=409 if not item.content_json else 404, detail=str(exc)) from exc

    div_obj = db.get(AssignmentDivision, item.division_id)
    div_idx = int(div_obj.division_index if div_obj else 1)
    div_sz = int(div_obj.student_count if div_obj else 100)
    short_arc = Path(zip_arcname_for_item(div_idx, item.division_student_index, div_sz)).stem
    dl_name = f"{short_arc}_v{ver_used}.docx"
    return FileResponse(
        path=str(docx_path),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=dl_name,
    )


def _download_single_item_pdf(
    *,
    db: Session,
    batch: AssignmentBatch,
    item: AssignmentItem,
    version: Optional[int],
) -> FileResponse:
    try:
        pdf_path, ver_used, _ = get_or_render_student_pdf_path(
            db,
            batch=batch,
            item=item,
            version_number=version,
        )
    except LookupError as exc:
        raise HTTPException(status_code=409 if not item.content_json else 404, detail=str(exc)) from exc
    except PdfConverterUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except PdfRenderTimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc

    div_obj = db.get(AssignmentDivision, item.division_id)
    div_idx = int(div_obj.division_index if div_obj else 1)
    div_sz = int(div_obj.student_count if div_obj else 100)
    short_arc = Path(zip_arcname_for_item(div_idx, item.division_student_index, div_sz)).stem
    dl_name = f"{short_arc}_v{ver_used}.pdf"
    return FileResponse(
        path=str(pdf_path),
        media_type="application/pdf",
        filename=dl_name,
    )


@router.get("/batches/{batch_id}/items/{item_id}/docx")
def download_batch_item_docx(
    batch_id: uuid.UUID,
    item_id: uuid.UUID,
    version: Optional[int] = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    batch = get_owned_batch(db, batch_id, user)
    item = db.query(AssignmentItem).filter(AssignmentItem.id == item_id, AssignmentItem.batch_id == batch.id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Assignment item not found")
    return _download_single_item_docx(db=db, batch=batch, item=item, version=version)


@router.get("/batches/{batch_id}/items/{item_id}/pdf")
def download_batch_item_pdf(
    batch_id: uuid.UUID,
    item_id: uuid.UUID,
    version: Optional[int] = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    batch = get_owned_batch(db, batch_id, user)
    item = db.query(AssignmentItem).filter(AssignmentItem.id == item_id, AssignmentItem.batch_id == batch.id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Assignment item not found")
    return _download_single_item_pdf(db=db, batch=batch, item=item, version=version)


@router.get("/items/{item_id}/docx")
def download_item_docx_alias(
    item_id: uuid.UUID,
    version: Optional[int] = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    require_faculty_role(db, user)
    item = db.get(AssignmentItem, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Assignment item not found")
    batch = get_owned_batch(db, item.batch_id, user)
    return _download_single_item_docx(db=db, batch=batch, item=item, version=version)


@router.get("/items/{item_id}/pdf")
def download_item_pdf_alias(
    item_id: uuid.UUID,
    version: Optional[int] = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    require_faculty_role(db, user)
    item = db.get(AssignmentItem, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Assignment item not found")
    batch = get_owned_batch(db, item.batch_id, user)
    return _download_single_item_pdf(db=db, batch=batch, item=item, version=version)


@router.post("/batches/{batch_id}/divisions/{division_index}/download-pdf-zip", response_model=AssignmentJobStatusResponse)
def export_division_pdf_zip(
    batch_id: uuid.UUID,
    division_index: int,
    body: Optional[DivisionPdfZipRequest] = Body(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Optional slow background job for per-division PDF ZIP when converter is available."""
    batch = get_owned_batch(db, batch_id, user)
    req = body or DivisionPdfZipRequest()
    try:
        if req.sync:
            job = execute_assignment_job_sync(
                str(batch.id),
                mode="division_pdf_zip",
                division_index=division_index,
            )
        else:
            job = enqueue_assignment_job(
                db,
                batch,
                mode="division_pdf_zip",
                division_index=division_index,
            )
    except PdfConverterUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ExportNotReadyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return AssignmentJobStatusResponse(**job.to_dict())
