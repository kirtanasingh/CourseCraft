import copy
import io
import json
import os
import shutil
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.paths import EXPORTS_DIR, REFERENCE_MATERIALS_DIR
from app.models.course import Course
from app.models.question_paper import QuestionPaper, ReferenceMaterial, QuestionPaperWorkflowDraft
from app.models.aap_section import AAPSection
from app.models.user import User
from app.services.assembly_service import build_context_from_db
from app.services.export_service import (
    build_paper_and_audit_zip_bytes,
    generate_audit_docx,
    generate_audit_docx_bytes,
    generate_question_paper_docx,
    generate_question_paper_docx_bytes,
    generate_model_answers_docx,
    generate_paper_and_audit_bundle_zip,
)
from app.services.paper_audit_builder import (
    build_autofill_details_for_course,
    build_live_audit_for_paper,
    build_paper_payload_from_db,
    check_notes_course_mismatch,
    get_studio_bundle_filenames,
)
from app.services.paper_bundle_job_service import (
    get_paper_bundle_job,
    get_paper_bundle_zip_bytes,
    start_paper_audit_bundle_job,
)
from app.services.question_paper_naming import (
    clean_course_code,
    map_exam_type_to_short_tag,
    get_question_paper_file_stem,
    get_question_paper_filename,
    get_model_answers_filename,
)
from app.services.question_paper_service import (
    generate_questions_for_paper,
    prepare_audit_feed_from_paper,
    regenerate_single_question,
    undo_single_question,
    validate_paper_structure,
)
from app.services.question_types_service import get_question_types_for_module
from app.services.question_generation_job_service import start_question_generation_job, get_generation_job
from app.services.reference_material_service import process_material_file
from app.services.question_paper_job_service import (
    cancel_material_analysis_job,
    get_question_paper_job,
    retry_material_analysis_job,
    retry_single_material_job,
    start_material_analysis_job,
)
from app.services.analytics_service import log_activity_event

router = APIRouter(prefix="/question-paper", tags=["question-paper"])
papers_router = APIRouter(prefix="/question-papers", tags=["question-papers"])

UPLOAD_DIR = REFERENCE_MATERIALS_DIR
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024  # 50 MB
MAX_FILES_COUNT = 10
ALLOWED_EXTENSIONS = {".pdf", ".pptx", ".ppt"}


def _assert_course_owner(db: Session, course_id: uuid.UUID, user: User) -> Course:
    course = db.get(Course, course_id)
    if not course or course.user_id != user.id:
        raise HTTPException(status_code=404, detail="Course not found")
    return course


def _assert_paper_owner(db: Session, paper_id: uuid.UUID, user: User) -> QuestionPaper:
    paper = db.get(QuestionPaper, paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Question paper not found")
    if paper.user_id:
        if paper.user_id != user.id:
            raise HTTPException(status_code=403, detail="Access denied: You do not own this question paper")
    else:
        course = db.get(Course, paper.course_id)
        if not course or course.user_id != user.id:
            raise HTTPException(status_code=403, detail="Access denied: You do not own this question paper")
    return paper


def _resolve_paper(
    db: Session,
    course_or_paper_id: uuid.UUID,
    user: User,
    paper_id: Optional[uuid.UUID] = None,
    exam_type: Optional[str] = None,
) -> Tuple[QuestionPaper, Course]:
    """Resolves a QuestionPaper and its associated Course robustly:
    - If paper_id is provided, looks up that specific QuestionPaper.
    - If course_or_paper_id matches a QuestionPaper row, looks up that paper and its course.
    - If course_or_paper_id matches a Course row, looks up the active/current paper version for that course.
    - Raises 404/403 with clear errors if not found or unauthorized.
    """
    # 1. Explicit paper_id query parameter
    if paper_id:
        paper = _assert_paper_owner(db, paper_id, user)
        course = db.get(Course, paper.course_id)
        if not course:
            raise HTTPException(status_code=404, detail="Associated course not found")
        return paper, course

    # 2. Check if course_or_paper_id is a QuestionPaper.id directly
    paper = db.get(QuestionPaper, course_or_paper_id)
    if paper:
        if paper.user_id and paper.user_id != user.id:
            raise HTTPException(status_code=403, detail="Access denied: You do not own this question paper")
        course = db.get(Course, paper.course_id)
        if course and course.user_id != user.id and not paper.user_id:
            raise HTTPException(status_code=403, detail="Access denied: You do not own this question paper")
        if not course:
            raise HTTPException(status_code=404, detail="Associated course not found")
        return paper, course

    # 3. Check if course_or_paper_id is a Course.id
    course = _assert_course_owner(db, course_or_paper_id, user)

    # If exam_type not given, try to detect from workflow draft
    if not exam_type:
        draft = (
            db.query(QuestionPaperWorkflowDraft)
            .filter(
                QuestionPaperWorkflowDraft.course_id == course.id,
                QuestionPaperWorkflowDraft.user_id == user.id,
            )
            .first()
        )
        if draft and draft.blueprint_config:
            exam_type = draft.blueprint_config.get("exam_type") or draft.blueprint_config.get("paper_details", {}).get("exam_type")

    query = db.query(QuestionPaper).filter(QuestionPaper.course_id == course.id)
    if exam_type:
        paper = query.filter(QuestionPaper.exam_type == exam_type).order_by(QuestionPaper.version.desc(), QuestionPaper.updated_at.desc()).first()
    else:
        paper = query.order_by(QuestionPaper.version.desc(), QuestionPaper.updated_at.desc()).first()

    if not paper:
        # Fallback to any paper for this course if specific exam_type query was empty
        paper = db.query(QuestionPaper).filter(QuestionPaper.course_id == course.id).order_by(QuestionPaper.version.desc(), QuestionPaper.updated_at.desc()).first()

    if not paper:
        raise HTTPException(status_code=404, detail="Question paper not found for this course")

    return paper, course


def _compute_paper_status(questions: List[Dict[str, Any]], current_status: str = "Draft") -> str:
    if current_status == "Exported":
        return "Exported"
    if not questions:
        return "Draft"
    has_flagged = any(
        q.get("needs_faculty_edit")
        or q.get("status") == "flagged"
        or "[Needs Faculty" in str(q.get("question_text", ""))
        or "INSUFFICIENT" in str(q.get("question_text", "")).upper()
        for q in questions
    )
    if has_flagged:
        return "Needs edits"
    all_approved = all(q.get("status") == "approved" for q in questions)
    if all_approved:
        return "Approved"
    return "Draft"


def _create_new_paper_version(db: Session, paper: QuestionPaper, user: User) -> QuestionPaper:
    course = db.get(Course, paper.course_id)
    course_name = course.course_name if course else "Course"

    max_v = (
        db.query(func.max(QuestionPaper.version))
        .filter(QuestionPaper.course_id == paper.course_id, QuestionPaper.exam_type == paper.exam_type)
        .scalar()
    ) or paper.version or 1
    new_version = max_v + 1

    new_paper = QuestionPaper(
        user_id=user.id,
        course_id=paper.course_id,
        title=f"{course_name} - {paper.exam_type} - {paper.exam_date or 'Draft'} (v{new_version})",
        exam_type=paper.exam_type,
        exam_date=paper.exam_date,
        duration=paper.duration,
        total_marks=paper.total_marks,
        version=new_version,
        status="Draft",
        structure_settings=copy.deepcopy(paper.structure_settings or {}),
        questions=copy.deepcopy(paper.questions or []),
        source_files=copy.deepcopy(paper.source_files or []),
        audit_data=copy.deepcopy(paper.audit_data or {}),
    )
    db.add(new_paper)
    db.commit()
    db.refresh(new_paper)
    return new_paper


@router.post("/{course_id}/analyze-materials")
async def analyze_materials(
    course_id: uuid.UUID,
    files: List[UploadFile] = File(...),
    session_id: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    Accepts multiple PDF/PPTX reference materials (up to 10 files, max 50 MB each),
    validates format/size, persists records, and enqueues background analysis.
    """
    course = await run_in_threadpool(_assert_course_owner, db, course_id, user)

    # 1. Validate file count
    if not files:
        raise HTTPException(status_code=400, detail="No files provided for analysis.")
    if len(files) > MAX_FILES_COUNT:
        raise HTTPException(
            status_code=400,
            detail=f"Maximum {MAX_FILES_COUNT} files allowed per upload session. Received {len(files)} files.",
        )

    sid = session_id or str(uuid.uuid4())
    file_records = []

    # 2. Validate file types and sizes
    for f in files:
        raw_fname = f.filename or "uploaded_file"
        fname = os.path.basename(raw_fname)
        ext = Path(fname).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file type '{ext}' for file '{fname}'. Only PDF and PPT/PPTX files are allowed.",
            )

        contents = await f.read()
        file_size = len(contents)
        if file_size > MAX_FILE_SIZE_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"File '{fname}' exceeds the 50 MB size limit ({file_size / (1024 * 1024):.1f} MB).",
            )

        if ext == ".pdf" and not contents.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid file content: '{fname}' is not a valid PDF document.",
            )
        if ext == ".pptx" and not contents.startswith(b"PK\x03\x04"):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid file content: '{fname}' is not a valid PPTX document.",
            )
        if ext == ".ppt" and not contents.startswith(b"\xd0\xcf\x11\xe0"):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid file content: '{fname}' is not a valid PPT document.",
            )

        dest_filename = f"{uuid.uuid4()}_{fname}"
        dest_path = UPLOAD_DIR / dest_filename

        def _persist_material_row():
            UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
            with open(dest_path, "wb") as buffer:
                buffer.write(contents)
            mat = ReferenceMaterial(
                course_id=course_id,
                session_id=sid,
                filename=fname,
                file_path=str(dest_path),
                file_type="slides" if ext in (".pptx", ".ppt") else "textbook",
                status="queued",
            )
            db.add(mat)
            db.commit()
            db.refresh(mat)
            return mat

        material = await run_in_threadpool(_persist_material_row)

        file_records.append({
            "material_id": material.id,
            "filename": fname,
            "file_path": str(dest_path),
            "file_type": material.file_type,
            "file_size": file_size,
        })

    # Start asynchronous background analysis job
    job = start_material_analysis_job(
        course_id=course_id,
        user_id=user.id,
        session_id=sid,
        file_records=file_records,
        course_name=course.course_name,
    )

    return {
        "job_id": job.job_id,
        "session_id": sid,
        "status": job.status,
        "files_count": len(file_records),
        "message": f"Started background analysis of {len(file_records)} files.",
    }


@router.get("/jobs/{job_id}")
def get_job_status(
    job_id: str,
    user: User = Depends(get_current_user),
):
    """Polls real-time progress of a material analysis background job."""
    job = get_question_paper_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Analysis job not found")
    return job.to_dict()


@router.post("/jobs/{job_id}/cancel")
def cancel_analysis_job_endpoint(
    job_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Cancels an active or stalled material analysis job while preserving any partial pages read."""
    job = get_question_paper_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Analysis job not found")
    if job.user_id != str(user.id):
        raise HTTPException(status_code=403, detail="Not authorized to cancel this analysis job")
    updated = cancel_material_analysis_job(job_id, db)
    if not updated:
        raise HTTPException(status_code=404, detail="Analysis job not found")
    return updated.to_dict()


@router.post("/jobs/{job_id}/continue-partial")
def continue_partial_analysis_job_endpoint(
    job_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Stops remaining extraction cleanly and waits briefly for partial pages/modules to finalize."""
    import time as _t

    job = get_question_paper_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Analysis job not found")
    if job.user_id != str(user.id):
        raise HTTPException(status_code=403, detail="Not authorized")
    if job.status in ("queued", "extracting", "ocr", "analyzing", "stalled"):
        cancel_material_analysis_job(job_id, db)
        deadline = _t.time() + 4.0
        while _t.time() < deadline:
            cur = get_question_paper_job(job_id)
            if cur and cur.analysis_summary and (cur.analysis_summary.get("modules") or []):
                cur.analysis_summary.setdefault(
                    "partial_note",
                    "Continued early using pages read so far; remaining pages were not included.",
                )
                return cur.to_dict()
            _t.sleep(0.2)
    cur = get_question_paper_job(job_id)
    return cur.to_dict() if cur else job.to_dict()


@router.post("/jobs/{job_id}/retry")
def retry_analysis_job_endpoint(
    job_id: str,
    force_refresh: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Retries a failed, stalled, or cancelled material analysis job without re-uploading."""
    job = get_question_paper_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Analysis job not found")
    if job.user_id != str(user.id):
        raise HTTPException(status_code=403, detail="Not authorized to retry this analysis job")
    try:
        new_job = retry_material_analysis_job(job_id, db, force_refresh=force_refresh)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "job_id": new_job.job_id,
        "session_id": new_job.session_id,
        "status": new_job.status,
        "files_count": len(new_job.files),
        "message": f"Retried background analysis of {len(new_job.files)} files.",
    }


@router.post("/materials/{material_id}/retry")
def retry_single_material_endpoint(
    material_id: uuid.UUID,
    force_refresh: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Retries extraction for a single failed/stalled ReferenceMaterial row."""
    mat = db.get(ReferenceMaterial, material_id)
    if not mat:
        raise HTTPException(status_code=404, detail="Material not found")
    course = _assert_course_owner(db, mat.course_id, user)
    new_job = retry_single_material_job(mat, user.id, course.course_name, db, force_refresh=force_refresh)
    return {
        "job_id": new_job.job_id,
        "session_id": new_job.session_id,
        "status": new_job.status,
        "files_count": 1,
        "message": f"Retried extraction for {mat.filename}.",
    }


@router.get("/generation-jobs/{job_id}")
def get_generation_job_status_route(
    job_id: str,
    user: User = Depends(get_current_user),
):
    """Polls real-time progress of a question generation background job."""
    job = get_generation_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Generation job not found")
    return job.to_dict()


@router.get("/{course_id}/workflow-draft")
def get_workflow_draft(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Retrieves saved Question Paper workflow draft state for current user and course."""
    _assert_course_owner(db, course_id, user)
    draft = (
        db.query(QuestionPaperWorkflowDraft)
        .filter(
            QuestionPaperWorkflowDraft.course_id == course_id,
            QuestionPaperWorkflowDraft.user_id == user.id,
        )
        .first()
    )
    if not draft:
        return {
            "exists": False,
            "course_id": str(course_id),
            "current_stage": "upload",
            "session_id": str(uuid.uuid4()),
            "uploaded_files": [],
            "analysis_summary": {},
            "blueprint_config": {},
        }

    return {
        "exists": True,
        "id": str(draft.id),
        "course_id": str(draft.course_id),
        "session_id": draft.session_id,
        "current_stage": draft.current_stage,
        "uploaded_files": draft.uploaded_files or [],
        "analysis_summary": draft.analysis_summary or {},
        "blueprint_config": draft.blueprint_config or {},
        "updated_at": draft.updated_at.isoformat() if draft.updated_at else None,
    }


@router.post("/{course_id}/workflow-draft")
def save_workflow_draft(
    course_id: uuid.UUID,
    payload: Dict[str, Any],
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Persists current workflow draft state across reloads."""
    _assert_course_owner(db, course_id, user)
    draft = (
        db.query(QuestionPaperWorkflowDraft)
        .filter(
            QuestionPaperWorkflowDraft.course_id == course_id,
            QuestionPaperWorkflowDraft.user_id == user.id,
        )
        .first()
    )

    stage = payload.get("current_stage", "upload")
    session_id = payload.get("session_id") or str(uuid.uuid4())
    files = payload.get("uploaded_files", [])
    summary = payload.get("analysis_summary", {})
    blueprint = payload.get("blueprint_config", {})

    if not draft:
        draft = QuestionPaperWorkflowDraft(
            user_id=user.id,
            course_id=course_id,
            session_id=session_id,
            current_stage=stage,
            uploaded_files=files,
            analysis_summary=summary,
            blueprint_config=blueprint,
        )
        db.add(draft)
    else:
        draft.current_stage = stage
        if session_id:
            draft.session_id = session_id
        if files:
            draft.uploaded_files = files
        if summary:
            draft.analysis_summary = summary
        if blueprint:
            draft.blueprint_config = blueprint

    db.commit()
    db.refresh(draft)

    return {
        "status": "saved",
        "current_stage": draft.current_stage,
        "session_id": draft.session_id,
    }


@router.delete("/{course_id}/workflow-draft")
def delete_workflow_draft(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Resets Question Paper workflow draft for fresh upload session."""
    _assert_course_owner(db, course_id, user)
    draft = (
        db.query(QuestionPaperWorkflowDraft)
        .filter(
            QuestionPaperWorkflowDraft.course_id == course_id,
            QuestionPaperWorkflowDraft.user_id == user.id,
        )
        .first()
    )
    if draft:
        db.delete(draft)
        db.commit()
    return {"status": "deleted"}


def get_scoped_reference_materials(
    db: Session,
    course_id: uuid.UUID,
    user_id: Optional[uuid.UUID] = None,
    session_id: Optional[str] = None,
) -> List[ReferenceMaterial]:
    """Strictly loads reference materials for the current course and session/draft.
    Only includes materials associated with the active draft's uploaded_files (or matching session_id),
    with valid status in ['complete', 'ready', 'partial']. Old or unrelated materials are never included.
    """
    draft = None
    if user_id:
        draft = (
            db.query(QuestionPaperWorkflowDraft)
            .filter(
                QuestionPaperWorkflowDraft.course_id == course_id,
                QuestionPaperWorkflowDraft.user_id == user_id,
            )
            .first()
        )
    if not draft:
        draft = (
            db.query(QuestionPaperWorkflowDraft)
            .filter(QuestionPaperWorkflowDraft.course_id == course_id)
            .order_by(QuestionPaperWorkflowDraft.updated_at.desc())
            .first()
        )

    allowed_ids = []
    allowed_filenames = []
    if draft and draft.uploaded_files:
        for f in draft.uploaded_files:
            if isinstance(f, dict):
                fid = f.get("material_id") or f.get("id") or f.get("file_id")
                if fid:
                    try:
                        allowed_ids.append(uuid.UUID(str(fid)))
                    except (ValueError, TypeError):
                        pass
                fname = f.get("filename") or f.get("name")
                if fname:
                    allowed_filenames.append(fname)

    query = db.query(ReferenceMaterial).filter(
        ReferenceMaterial.course_id == course_id,
        ReferenceMaterial.status.in_(["complete", "ready", "partial"]),
    )

    if allowed_ids or allowed_filenames:
        clauses = []
        if allowed_ids:
            clauses.append(ReferenceMaterial.id.in_(allowed_ids))
        if allowed_filenames:
            clauses.append(ReferenceMaterial.filename.in_(allowed_filenames))
        query = query.filter(or_(*clauses))
    elif session_id:
        query = query.filter(ReferenceMaterial.session_id == session_id)
    elif draft and draft.session_id:
        query = query.filter(ReferenceMaterial.session_id == draft.session_id)
    else:
        return []

    materials = query.all()

    # Deduplicate by filename taking the latest record that has chunks
    deduped: Dict[str, ReferenceMaterial] = {}
    for m in materials:
        if m.filename not in deduped:
            deduped[m.filename] = m
        else:
            cur = deduped[m.filename]
            if (len(m.chunks or []) > len(cur.chunks or [])) or (m.created_at and cur.created_at and m.created_at > cur.created_at):
                deduped[m.filename] = m

    resolved_materials = list(deduped.values())

    # Sync draft uploaded_files IDs if mismatched
    if draft and draft.uploaded_files and resolved_materials:
        updated_files = []
        changed = False
        for f in draft.uploaded_files:
            if isinstance(f, dict):
                f_copy = dict(f)
                matched_mat = next((rm for rm in resolved_materials if rm.filename == (f.get("filename") or f.get("name"))), None)
                if matched_mat and str(f.get("id")) != str(matched_mat.id):
                    f_copy["id"] = str(matched_mat.id)
                    f_copy["material_id"] = str(matched_mat.id)
                    changed = True
                updated_files.append(f_copy)
            else:
                updated_files.append(f)
        if changed:
            draft.uploaded_files = updated_files
            try:
                db.commit()
            except Exception:
                db.rollback()

    return resolved_materials


def extract_chunks_from_materials(materials: List[ReferenceMaterial], session_id: Optional[str] = None) -> List[Dict[str, Any]]:
    all_chunks = []
    for m in materials:
        if m.chunks:
            meta = m.analysis_metadata or {}
            for ch in m.chunks:
                ch_copy = dict(ch)
                ch_copy["material_id"] = str(m.id)
                ch_copy["filename"] = m.filename
                ch_copy["session_id"] = session_id or m.session_id or ""
                ch_copy["course_id"] = str(m.course_id)
                ch_copy["page"] = ch.get("page_or_slide") or ch.get("page", 1)
                ch_copy["analysis_metadata"] = meta
                all_chunks.append(ch_copy)
    return all_chunks


@router.get("/{course_id}/modules/{module_id}/question-types")
def get_module_question_types_endpoint(
    course_id: uuid.UUID,
    module_id: str,
    module_name: Optional[str] = Query(None),
    session_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Returns 4-8 tailored question types for a module, cached per module."""
    course = _assert_course_owner(db, course_id, user)
    draft = (
        db.query(QuestionPaperWorkflowDraft)
        .filter(
            QuestionPaperWorkflowDraft.course_id == course_id,
            QuestionPaperWorkflowDraft.user_id == user.id,
        )
        .first()
    )

    mod_name = module_name or f"Module {module_id}"
    content_types: List[str] = []
    topics: List[str] = []

    if draft and draft.analysis_summary:
        modules = draft.analysis_summary.get("modules", [])
        for m in modules:
            if (
                str(m.get("id")) == str(module_id)
                or str(m.get("module_number")) == str(module_id)
                or m.get("name") == module_name
            ):
                mod_name = m.get("name") or mod_name
                content_types = m.get("content_types", [])
                topics = m.get("topics", [])
                break

    materials = get_scoped_reference_materials(db, course_id, user.id, session_id)
    sample_chunks: List[Dict[str, Any]] = []
    for m in materials:
        if m.chunks:
            for c in m.chunks:
                if str(c.get("module")) == str(module_id) or str(c.get("module_no")) == str(module_id) or any(
                    str(module_id) in str(mod) for mod in c.get("modules", [])
                ):
                    sample_chunks.append(c)

    q_types = get_question_types_for_module(
        module_id=module_id,
        module_name=mod_name,
        content_types=content_types,
        topics=topics,
        sample_chunks=sample_chunks,
        course_name=course.course_name,
    )
    return {
        "module_id": module_id,
        "module_name": mod_name,
        "question_types": q_types,
    }


@router.post("/{course_id}/modules/{module_id}/question-types")
def post_module_question_types_endpoint(
    course_id: uuid.UUID,
    module_id: str,
    payload: Dict[str, Any],
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Allows direct provision of module_name, content_types, and topics for generating question types."""
    course = _assert_course_owner(db, course_id, user)
    mod_name = payload.get("module_name") or f"Module {module_id}"
    content_types = payload.get("content_types") or []
    topics = payload.get("topics") or []
    session_id = payload.get("session_id")

    materials = get_scoped_reference_materials(db, course_id, user.id, session_id)
    sample_chunks: List[Dict[str, Any]] = []
    for m in materials:
        if m.chunks:
            for c in m.chunks:
                if str(c.get("module")) == str(module_id) or str(c.get("module_no")) == str(module_id) or any(
                    str(module_id) in str(mod) for mod in c.get("modules", [])
                ):
                    sample_chunks.append(c)

    q_types = get_question_types_for_module(
        module_id=module_id,
        module_name=mod_name,
        content_types=content_types,
        topics=topics,
        sample_chunks=sample_chunks,
        course_name=course.course_name,
    )
    return {
        "module_id": module_id,
        "module_name": mod_name,
        "question_types": q_types,
    }


@router.post("/{course_id}/materials")
async def upload_reference_material(
    course_id: uuid.UUID,
    file: UploadFile = File(...),
    file_type: str = Form("reference_book"),  # textbook, reference_book, slides
    modules_covered: str = Form("[]"),        # JSON array of strings, e.g. ["Module 1", "Module 2"]
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Uploads a textbook PDF or PPT/PPTX slide deck, extracts text/notes, and indexes chunks."""
    await run_in_threadpool(_assert_course_owner, db, course_id, user)

    # 1. Validate file extension and path traversal sanitization
    raw_filename = file.filename or "uploaded_file"
    safe_filename = os.path.basename(raw_filename)
    ext = Path(safe_filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed types: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    # 2. Validate file size (max 25MB)
    contents = await file.read()
    max_size = 25 * 1024 * 1024
    if len(contents) > max_size:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds maximum allowed size of 25MB ({len(contents) / (1024 * 1024):.1f}MB uploaded).",
        )

    # 3. Validate content magic bytes (genuine PDF / PPTX signature)
    if ext == ".pdf" and not contents.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid file content: '{safe_filename}' is not a valid PDF document.",
        )
    if ext == ".pptx" and not contents.startswith(b"PK\x03\x04"):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid file content: '{safe_filename}' is not a valid PPTX document.",
        )
    if ext == ".ppt" and not contents.startswith(b"\xd0\xcf\x11\xe0"):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid file content: '{safe_filename}' is not a valid PPT document.",
        )

    try:
        mods = json.loads(modules_covered) if modules_covered else []
    except Exception:
        mods = [modules_covered] if modules_covered else []

    dest_filename = f"{uuid.uuid4()}_{safe_filename}"
    dest_path = UPLOAD_DIR / dest_filename

    def _save_and_process_material():
        dest_path.write_bytes(contents)
        mat = ReferenceMaterial(
            course_id=course_id,
            filename=safe_filename,
            file_path=str(dest_path),
            file_type=file_type,
            modules_covered=mods,
            status="processing",
        )
        db.add(mat)
        db.commit()
        db.refresh(mat)

        try:
            chunks = process_material_file(dest_path, file_type, mods)
            mat.chunks = chunks
            mat.status = "ready"
            mat.extracted_text = "\n\n".join([c["text"] for c in chunks[:10]])
        except Exception as e:
            mat.status = "error"
            mat.error_message = str(e)

        db.commit()
        db.refresh(mat)
        return mat

    material = await run_in_threadpool(_save_and_process_material)

    return {
        "id": str(material.id),
        "filename": material.filename,
        "file_type": material.file_type,
        "modules_covered": material.modules_covered,
        "status": material.status,
        "chunks_count": len(material.chunks or []),
        "error_message": material.error_message,
    }


@router.get("/{course_id}/materials")
def list_reference_materials(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Lists all uploaded reference books and slides for a course."""
    _assert_course_owner(db, course_id, user)
    materials = db.query(ReferenceMaterial).filter(ReferenceMaterial.course_id == course_id).all()
    return [
        {
            "id": str(m.id),
            "filename": m.filename,
            "file_type": m.file_type,
            "modules_covered": m.modules_covered,
            "status": m.status,
            "chunks_count": len(m.chunks or []),
            "created_at": m.created_at.isoformat() if m.created_at else None,
            "error_message": m.error_message,
        }
        for m in materials
    ]


@router.delete("/materials/{material_id}")
def delete_reference_material(
    material_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Deletes an uploaded reference material file and its chunks."""
    mat = db.get(ReferenceMaterial, material_id)
    if not mat:
        raise HTTPException(status_code=404, detail="Material not found")
    _assert_course_owner(db, mat.course_id, user)

    try:
        if Path(mat.file_path).exists():
            Path(mat.file_path).unlink()
    except Exception:
        pass

    db.delete(mat)
    db.commit()
    return {"status": "deleted"}


@router.get("/{course_id}/autofill-details")
def get_paper_autofill_details(
    course_id: uuid.UUID,
    exam_type: str = Query("MSE-2"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Returns Step 2 Examination Paper Details autofilled from the single course record + structure facts."""
    course = _assert_course_owner(db, course_id, user)
    return build_autofill_details_for_course(db, course, user, exam_type=exam_type)


@router.post("/{course_id}/check-topic-mismatch")
def check_paper_topic_mismatch_endpoint(
    course_id: uuid.UUID,
    payload: Optional[Dict[str, Any]] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Checks whether uploaded notes topics mismatch the selected course's syllabus modules."""
    course = _assert_course_owner(db, course_id, user)
    body = payload or {}
    return check_notes_course_mismatch(
        db,
        course,
        session_id=body.get("session_id"),
        uploaded_topics=body.get("uploaded_topics"),
        uploaded_filenames=body.get("uploaded_filenames"),
    )


@router.get("/{course_id}/paper")
def get_or_create_paper(
    course_id: uuid.UUID,
    exam_type: str = Query("MSE-2"),
    paper_id: Optional[uuid.UUID] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Retrieves current question paper (or specified paper_id) or returns default structure for the exam type."""
    course = _assert_course_owner(db, course_id, user)
    if paper_id:
        paper = _assert_paper_owner(db, paper_id, user)
    else:
        paper = (
            db.query(QuestionPaper)
            .filter(QuestionPaper.course_id == course_id, QuestionPaper.exam_type == exam_type)
            .order_by(QuestionPaper.updated_at.desc())
            .first()
        )

    if paper:
        title = paper.title or f"{course.course_name} - {paper.exam_type} - {paper.exam_date or 'Draft'}"
        return {
            "id": str(paper.id),
            "user_id": str(paper.user_id) if paper.user_id else str(user.id),
            "title": title,
            "version": paper.version or 1,
            "course_id": str(paper.course_id),
            "course_name": course.course_name,
            "course_code": course.course_code,
            "exam_type": paper.exam_type,
            "exam_date": paper.exam_date,
            "duration": paper.duration,
            "total_marks": paper.total_marks,
            "status": paper.status or "Draft",
            "source_files": paper.source_files or [],
            "structure_settings": paper.structure_settings or {},
            "questions": paper.questions or [],
            "audit_data": paper.audit_data or {},
            "created_at": paper.created_at.isoformat() if paper.created_at else None,
            "updated_at": paper.updated_at.isoformat() if paper.updated_at else None,
        }

    # Default VIT structure: Q1 (Solve any 2 of 3, 5 marks each = 10), Q2 (Solve any 1 of 2, 10 marks each = 10)
    default_structure = {
        "total_marks": 20,
        "questions_config": [
            {
                "question_number": 1,
                "choice_rule": "Solve any two (5 marks each)",
                "marks_per_subquestion": 5,
                "num_attempt": 2,
                "sub_questions": [
                    {"sub_letter": "A", "module_no": "1", "co_mapped": "CO1", "bloom_level": "Understand", "category": "30% From Assignments"},
                    {"sub_letter": "B", "module_no": "2", "co_mapped": "CO2", "bloom_level": "Analyze", "category": "40% Other than Assignments & Advanced"},
                    {"sub_letter": "C", "module_no": "2", "co_mapped": "CO2", "bloom_level": "Apply", "category": "30% GATE / Thought Provoking"},
                ],
            },
            {
                "question_number": 2,
                "choice_rule": "Solve any one (10 marks each)",
                "marks_per_subquestion": 10,
                "num_attempt": 1,
                "sub_questions": [
                    {"sub_letter": "A", "module_no": "3", "co_mapped": "CO3", "bloom_level": "Apply", "category": "40% Other than Assignments & Advanced"},
                    {"sub_letter": "B", "module_no": "4", "co_mapped": "CO4", "bloom_level": "Analyze", "category": "30% GATE / Thought Provoking"},
                ],
            },
        ],
    }

    return {
        "id": None,
        "course_id": str(course_id),
        "exam_type": exam_type,
        "exam_date": "05/10/2026",
        "duration": "45 min",
        "total_marks": 20,
        "status": "draft",
        "structure_settings": default_structure,
        "questions": [],
        "audit_data": {},
    }


@router.post("/{course_id}/settings")
def save_paper_settings(
    course_id: uuid.UUID,
    payload: Dict[str, Any],
    paper_id: Optional[uuid.UUID] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Saves paper structure settings with validation of totals, modules, and categories."""
    course = _assert_course_owner(db, course_id, user)
    exam_type = payload.get("exam_type", "MSE-2")
    structure = payload.get("structure_settings", {})
    modules_config = payload.get("modules_config") or structure.get("modules_config") or []
    paper_details = payload.get("paper_details") or structure.get("paper_details") or {}
    
    # Keep paper_details inside structure
    if paper_details and "paper_details" not in structure:
        structure["paper_details"] = paper_details
    if modules_config and "modules_config" not in structure:
        structure["modules_config"] = modules_config

    validation = validate_paper_structure(
        structure,
        weightage_config=modules_config,
        modules_config=modules_config,
    )

    if paper_id:
        paper = _assert_paper_owner(db, paper_id, user)
        if paper.status == "Exported":
            paper = _create_new_paper_version(db, paper, user)
    else:
        paper = (
            db.query(QuestionPaper)
            .filter(QuestionPaper.course_id == course_id, QuestionPaper.exam_type == exam_type)
            .order_by(QuestionPaper.updated_at.desc())
            .first()
        )

    exam_date = paper_details.get("exam_date") or payload.get("exam_date", paper.exam_date if paper else "05/10/2026")
    duration = paper_details.get("duration") or payload.get("duration", paper.duration if paper else "45 min")
    total_marks = paper_details.get("total_marks") or payload.get("total_marks", paper.total_marks if paper else 20)
    title = f"{course.course_name} - {exam_type} - {exam_date}"

    if not paper or (not paper_id and paper.status == "Exported"):
        next_version = (paper.version + 1) if paper and paper.status == "Exported" else 1
        paper = QuestionPaper(
            user_id=user.id,
            course_id=course_id,
            title=f"{title} (v{next_version})" if next_version > 1 else title,
            exam_type=exam_type,
            exam_date=exam_date,
            duration=duration,
            total_marks=total_marks,
            version=next_version,
            structure_settings=structure,
            status="Draft",
        )
        db.add(paper)
    else:
        paper.user_id = user.id
        paper.title = title
        paper.exam_date = exam_date
        paper.duration = duration
        paper.total_marks = total_marks
        paper.structure_settings = structure

    db.commit()
    db.refresh(paper)

    return {
        "id": str(paper.id),
        "version": paper.version,
        "title": paper.title,
        "status": "saved",
        "validation": validation,
    }


@router.post("/{course_id}/generate")
def generate_questions(
    course_id: uuid.UUID,
    payload: Dict[str, Any],
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Generates scenario-based exam questions using Groq grounded in uploaded reference materials."""
    course = _assert_course_owner(db, course_id, user)
    exam_type = payload.get("exam_type", "MSE-2")
    structure = payload.get("structure_settings") or {}
    modules_config = payload.get("modules_config") or structure.get("modules_config") or []
    paper_details = payload.get("paper_details") or structure.get("paper_details") or {}
    override_weightage_warning = bool(payload.get("override_weightage_warning", False))
    session_id = payload.get("session_id")

    # Keep paper_details and modules_config inside structure
    if paper_details and "paper_details" not in structure:
        structure["paper_details"] = paper_details
    if modules_config and "modules_config" not in structure:
        structure["modules_config"] = modules_config

    # Strict Backend Validation
    validation = validate_paper_structure(
        structure,
        weightage_config=modules_config,
        modules_config=modules_config,
    )

    # 1. Blocking validation:
    if not validation["valid"]:
        print(f"!!! SAVE SETTINGS VALIDATION BLOCKED for course {course_id}: {validation['errors']}")
        raise HTTPException(
            status_code=400,
            detail={
                "message": f"Question paper validation failed: {'; '.join(validation['errors'])}",
                "errors": validation["errors"],
                "warnings": validation["warnings"],
                "target_vs_actual": validation.get("target_vs_actual", []),
            },
        )

    # 2. Warning validation: module weightage deviation > 10%
    if validation.get("has_weightage_warning") and not override_weightage_warning:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Question paper module weightages deviate by >10% from target. Confirmation required.",
                "errors": [],
                "warnings": validation["warnings"],
                "target_vs_actual": validation.get("target_vs_actual", []),
                "requires_override_confirmation": True,
            },
        )

    materials = get_scoped_reference_materials(db, course_id, user.id, session_id)
    all_chunks = extract_chunks_from_materials(materials)

    sections = db.query(AAPSection).filter(AAPSection.course_id == course_id).all()
    context = build_context_from_db(course, sections)

    generated = generate_questions_for_paper(
        course_name=paper_details.get("subject") or course.course_name,
        settings_dict=structure,
        all_chunks=all_chunks,
        course_context=context,
        session_id=session_id,
    )

    exam_date = paper_details.get("exam_date") or payload.get("exam_date", "05/10/2026")
    duration = paper_details.get("duration") or payload.get("duration", "45 min")
    total_marks = paper_details.get("total_marks") or payload.get("total_marks", 20)
    paper_title = f"{course.course_name} - {exam_type} - {exam_date}"
    source_file_names = list(set([m.filename for m in materials if m.filename]))
    if not source_file_names:
        source_file_names = list(set([c.get("filename") for c in all_chunks if c.get("filename")]))
    calc_status = _compute_paper_status(generated, "Draft")

    paper = (
        db.query(QuestionPaper)
        .filter(QuestionPaper.course_id == course_id, QuestionPaper.exam_type == exam_type)
        .order_by(QuestionPaper.created_at.desc())
        .first()
    )
    if not paper or paper.status == "Exported":
        next_version = (paper.version + 1) if paper and paper.status == "Exported" else 1
        paper = QuestionPaper(
            user_id=user.id,
            course_id=course_id,
            title=f"{paper_title} (v{next_version})" if next_version > 1 else paper_title,
            exam_type=exam_type,
            exam_date=exam_date,
            duration=duration,
            total_marks=total_marks,
            version=next_version,
            structure_settings=structure,
            questions=generated,
            source_files=source_file_names,
            status=calc_status,
        )
        db.add(paper)
    else:
        paper.user_id = user.id
        paper.title = paper_title
        paper.exam_date = exam_date
        paper.duration = duration
        paper.total_marks = total_marks
        paper.questions = generated
        paper.source_files = source_file_names
        paper.status = calc_status
        paper.structure_settings = structure

    # Also update workflow draft
    draft = db.query(QuestionPaperWorkflowDraft).filter(
        QuestionPaperWorkflowDraft.course_id == course_id,
        QuestionPaperWorkflowDraft.user_id == user.id,
    ).first()
    if draft:
        draft.current_stage = "questions"
        b_cfg = draft.blueprint_config or {}
        b_cfg["generated_questions"] = generated
        draft.blueprint_config = b_cfg

    db.commit()
    db.refresh(paper)

    log_activity_event(
        db=db,
        user_id=user.id,
        event_type="question_paper_created",
        course_id=course_id,
        metadata={
            "description": f"Generated {exam_type} question paper with {len(generated)} questions",
            "exam_type": exam_type,
            "questions_count": len(generated),
        },
    )

    return {
        "id": str(paper.id),
        "status": paper.status,
        "questions": paper.questions,
        "validation": validation,
    }


@router.post("/{course_id}/generate-job")
def start_question_generation_job_endpoint(
    course_id: uuid.UUID,
    payload: Dict[str, Any],
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Enqueues asynchronous background question generation job using Groq with live progress."""
    course = _assert_course_owner(db, course_id, user)
    exam_type = payload.get("exam_type", "MSE-2")
    structure = dict(payload.get("structure_settings") or {})
    if not structure:
        structure = dict(payload)
    if "questions_config" in payload and "questions_config" not in structure:
        structure["questions_config"] = payload["questions_config"]
    if "total_marks" in payload and "total_marks" not in structure:
        structure["total_marks"] = payload["total_marks"]

    modules_config = payload.get("modules_config") or structure.get("modules_config") or []
    paper_details = payload.get("paper_details") or structure.get("paper_details") or {}
    override_weightage_warning = bool(payload.get("override_weightage_warning", False))
    session_id = payload.get("session_id") or str(uuid.uuid4())

    if paper_details and "paper_details" not in structure:
        structure["paper_details"] = paper_details
    if modules_config and "modules_config" not in structure:
        structure["modules_config"] = modules_config

    validation = validate_paper_structure(
        structure,
        weightage_config=modules_config,
        modules_config=modules_config,
    )

    if not validation["valid"]:
        print(f"!!! GENERATE JOB VALIDATION BLOCKED for course {course_id}: {validation['errors']}")
        raise HTTPException(
            status_code=400,
            detail={
                "message": f"Question paper validation failed: {'; '.join(validation['errors'])}",
                "errors": validation["errors"],
                "warnings": validation["warnings"],
                "target_vs_actual": validation.get("target_vs_actual", []),
            },
        )

    if validation.get("has_weightage_warning") and not override_weightage_warning:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Question paper module weightages deviate by >10% from target. Confirmation required.",
                "errors": [],
                "warnings": validation["warnings"],
                "target_vs_actual": validation.get("target_vs_actual", []),
                "requires_override_confirmation": True,
            },
        )

    # Hand off chunk loading, context assembly, and per-question LLM generation
    # to the background worker so this HTTP endpoint returns in <200ms.
    job = start_question_generation_job(
        course_id=course_id,
        user_id=user.id,
        session_id=session_id,
        exam_type=exam_type,
        course_name=paper_details.get("subject") or course.course_name,
        structure_settings=structure,
        all_chunks=None,
        course_context=None,
    )

    return {
        "job_id": job.job_id,
        "status": job.status,
        "progress": job.progress,
        "completed_questions": job.completed_questions,
        "total_questions": job.total_questions,
        "current_step_label": job.current_step_label,
        "message": job.current_message,
    }


@router.put("/{course_id}/questions/{question_id}")
def update_single_question(
    course_id: uuid.UUID,
    question_id: str,
    payload: Dict[str, Any],
    paper_id: Optional[uuid.UUID] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Edits text, Bloom level, CO, or marks of a specific question. Creates new version if exported."""
    paper, course = _resolve_paper(db, course_id, user, paper_id=paper_id)

    if not paper or not paper.questions:
        raise HTTPException(status_code=404, detail="No questions found for this paper")

    is_new_version = False
    if paper.status == "Exported":
        paper = _create_new_paper_version(db, paper, user)
        is_new_version = True

    updated = []
    found = False
    for q in paper.questions:
        if q.get("id") == question_id:
            found = True
            q_copy = dict(q)
            q_copy.update(payload)
            q_copy["id"] = question_id
            # Faculty manual edit resolves flag and approves question
            q_copy["status"] = "approved"
            q_copy["needs_faculty_edit"] = False
            q_copy["flag_reason"] = ""
            updated.append(q_copy)
        else:
            updated.append(q)

    if not found:
        raise HTTPException(status_code=404, detail=f"Question with ID '{question_id}' not found in paper")

    paper.questions = updated
    paper.status = _compute_paper_status(updated, "Draft")
    db.commit()

    draft = db.query(QuestionPaperWorkflowDraft).filter(
        QuestionPaperWorkflowDraft.course_id == course.id,
        QuestionPaperWorkflowDraft.user_id == user.id,
    ).first()
    if draft and draft.blueprint_config:
        b_cfg = dict(draft.blueprint_config)
        b_cfg["generated_questions"] = updated
        draft.blueprint_config = b_cfg
        db.commit()

    return {
        "status": "updated",
        "question": payload,
        "paper_id": str(paper.id),
        "version": paper.version,
        "is_new_version": is_new_version,
    }


@router.post("/{course_id}/questions/{question_id}/regenerate")
def regenerate_single_question_endpoint(
    course_id: uuid.UUID,
    question_id: str,
    payload: Optional[Dict[str, Any]] = None,
    paper_id: Optional[uuid.UUID] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Regenerates a single question in-place: must differ from current and all other questions."""
    paper, course = _resolve_paper(db, course_id, user, paper_id=paper_id)

    if not paper or not paper.questions:
        raise HTTPException(status_code=404, detail="No questions found for this paper")

    is_new_version = False
    if paper.status == "Exported":
        paper = _create_new_paper_version(db, paper, user)
        is_new_version = True

    session_id = payload.get("session_id") if payload else None
    materials = get_scoped_reference_materials(db, course.id, user.id, session_id)
    all_chunks = extract_chunks_from_materials(materials)

    sections = db.query(AAPSection).filter(AAPSection.course_id == course.id).all()
    context = build_context_from_db(course, sections)

    updated_questions = list(paper.questions)
    try:
        res = regenerate_single_question(
            course_name=course.course_name,
            target_question_id=question_id,
            all_questions=updated_questions,
            all_chunks=all_chunks,
            session_id=session_id,
            course_context=context,
        )
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))

    if not res.get("success"):
        # ATOMIC SAFETY (Requirement B.4): Keep the old question and its status.
        # Save notice onto paper so faculty can see the real failure reason.
        paper.questions = updated_questions
        db.commit()
        return {
            "status": "failed",
            "message": res.get("error"),
            "question": res.get("question"),
            "paper_id": str(paper.id),
            "version": paper.version,
            "is_new_version": False,
        }

    new_q = res["question"]
    new_q["id"] = question_id
    paper.questions = updated_questions
    paper.status = _compute_paper_status(updated_questions, "Draft")
    db.commit()

    draft = db.query(QuestionPaperWorkflowDraft).filter(
        QuestionPaperWorkflowDraft.course_id == course.id,
        QuestionPaperWorkflowDraft.user_id == user.id,
    ).first()
    if draft and draft.blueprint_config:
        b_cfg = dict(draft.blueprint_config)
        b_cfg["generated_questions"] = updated_questions
        draft.blueprint_config = b_cfg
        db.commit()

    return {
        "status": "regenerated",
        "question": new_q,
        "paper_id": str(paper.id),
        "version": paper.version,
        "is_new_version": is_new_version,
    }


@router.post("/{course_id}/questions/{question_id}/undo")
def undo_question_endpoint(
    course_id: uuid.UUID,
    question_id: str,
    paper_id: Optional[uuid.UUID] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Restores the previous version of a question from its version history (Requirement B.4)."""
    paper, course = _resolve_paper(db, course_id, user, paper_id=paper_id)
    if not paper or not paper.questions:
        raise HTTPException(status_code=404, detail="No questions found for this paper")

    updated_questions = list(paper.questions)
    try:
        restored_q = undo_single_question(question_id, updated_questions)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))

    paper.questions = updated_questions
    paper.status = _compute_paper_status(updated_questions, "Draft")
    db.commit()

    draft = db.query(QuestionPaperWorkflowDraft).filter(
        QuestionPaperWorkflowDraft.course_id == course.id,
        QuestionPaperWorkflowDraft.user_id == user.id,
    ).first()
    if draft and draft.blueprint_config:
        b_cfg = dict(draft.blueprint_config)
        b_cfg["generated_questions"] = updated_questions
        draft.blueprint_config = b_cfg
        db.commit()

    return {
        "status": "undone",
        "question": restored_q,
        "paper_id": str(paper.id),
        "version": paper.version,
    }


@router.put("/{course_id}/questions/{question_id}/approve")
def approve_question_endpoint(
    course_id: uuid.UUID,
    question_id: str,
    paper_id: Optional[uuid.UUID] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Approves a single question in the review stage. Disallows approving flagged questions."""
    paper, course = _resolve_paper(db, course_id, user, paper_id=paper_id)

    if not paper or not paper.questions:
        raise HTTPException(status_code=404, detail="No questions found for this paper")

    is_new_version = False
    if paper.status == "Exported":
        paper = _create_new_paper_version(db, paper, user)
        is_new_version = True

    updated = []
    found = False
    for q in paper.questions:
        if q.get("id") == question_id:
            found = True
            q_text = str(q.get("question_text", ""))
            if (
                q.get("needs_faculty_edit")
                or "[Needs Faculty" in q_text
                or "INSUFFICIENT" in q_text.upper()
            ):
                raise HTTPException(
                    status_code=400,
                    detail="Cannot approve a flagged question with placeholder text. Please click 'Edit Question' to provide technical content before approving.",
                )
            q_copy = dict(q)
            q_copy["id"] = question_id
            q_copy["status"] = "approved"
            q_copy["needs_faculty_edit"] = False
            q_copy["flag_reason"] = ""
            updated.append(q_copy)
        else:
            updated.append(q)

    if not found:
        raise HTTPException(status_code=404, detail=f"Question with ID '{question_id}' not found in paper")

    paper.questions = updated
    paper.status = _compute_paper_status(updated, "Draft")
    db.commit()

    draft = db.query(QuestionPaperWorkflowDraft).filter(
        QuestionPaperWorkflowDraft.course_id == course.id,
        QuestionPaperWorkflowDraft.user_id == user.id,
    ).first()
    if draft and draft.blueprint_config:
        b_cfg = dict(draft.blueprint_config)
        b_cfg["generated_questions"] = updated
        draft.blueprint_config = b_cfg
        db.commit()

    return {
        "status": "approved",
        "question_id": question_id,
        "paper_id": str(paper.id),
        "version": paper.version,
        "is_new_version": is_new_version,
    }


@router.put("/{course_id}/approve-all")
def approve_all_questions_endpoint(
    course_id: uuid.UUID,
    paper_id: Optional[uuid.UUID] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Approves all verified questions in the paper, skipping flagged placeholder questions."""
    paper, course = _resolve_paper(db, course_id, user, paper_id=paper_id)

    if not paper or not paper.questions:
        raise HTTPException(status_code=404, detail="No questions found for this paper")

    is_new_version = False
    if paper.status == "Exported":
        paper = _create_new_paper_version(db, paper, user)
        is_new_version = True

    updated = []
    approved_count = 0
    skipped_flagged_count = 0
    for q in paper.questions:
        q_copy = dict(q)
        q_text = str(q.get("question_text", ""))
        is_flagged = (
            q.get("needs_faculty_edit")
            or q.get("status") == "flagged"
            or "[Needs Faculty" in q_text
            or "INSUFFICIENT" in q_text.upper()
        )
        if not is_flagged:
            q_copy["status"] = "approved"
            q_copy["needs_faculty_edit"] = False
            q_copy["flag_reason"] = ""
            approved_count += 1
        else:
            skipped_flagged_count += 1
        updated.append(q_copy)

    paper.questions = updated
    paper.status = _compute_paper_status(updated, "Draft")
    db.commit()

    draft = db.query(QuestionPaperWorkflowDraft).filter(
        QuestionPaperWorkflowDraft.course_id == course.id,
        QuestionPaperWorkflowDraft.user_id == user.id,
    ).first()
    if draft and draft.blueprint_config:
        b_cfg = dict(draft.blueprint_config)
        b_cfg["generated_questions"] = updated
        draft.blueprint_config = b_cfg
        db.commit()

    return {
        "status": "all_approved",
        "count": approved_count,
        "approved_count": approved_count,
        "skipped_flagged_count": skipped_flagged_count,
        "paper_id": str(paper.id),
        "version": paper.version,
        "is_new_version": is_new_version,
        "message": (
            f"Approved {approved_count} verified question(s). Skipped {skipped_flagged_count} flagged question(s) requiring faculty edit."
            if skipped_flagged_count
            else f"All {approved_count} questions approved."
        ),
    }


@router.post("/{course_id}/finalize")
def finalize_question_paper(
    course_id: uuid.UUID,
    paper_id: Optional[uuid.UUID] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Finalizes question paper and computes live Audit document data from current saved paper."""
    paper, course = _resolve_paper(db, course_id, user, paper_id=paper_id)

    if not paper or not paper.questions:
        raise HTTPException(status_code=400, detail="Generate questions before finalizing paper")

    audit_data = build_live_audit_for_paper(db, paper, course)

    paper.status = "finalized"
    paper.audit_data = audit_data
    db.commit()

    # Keep cached Review Hub Audit/QP sections synchronized with the finalized paper without heavy context rebuild
    from app.models.aap_section import AAPSection
    from app.services.document_prefill_service import prefill_audit_sections

    audit_secs = (
        db.query(AAPSection)
        .filter(
            AAPSection.course_id == course.id,
            AAPSection.document_type.in_(("audit", "question_paper", "aap")),
        )
        .all()
    )
    if any(s.document_type in ("audit", "question_paper") for s in audit_secs):
        aap_by_key = {s.section_key: s.content for s in audit_secs if (s.document_type or "aap") == "aap"}
        mods = (aap_by_key.get("modules") or []) if isinstance(aap_by_key.get("modules"), list) else []
        cos = (aap_by_key.get("course_outcomes") or []) if isinstance(aap_by_key.get("course_outcomes"), list) else []
        light_ctx = {"modules": mods, "course_outcomes": cos}
        fresh_audit = prefill_audit_sections(course, light_ctx, paper=paper, db=db)
        p_details = (paper.structure_settings or {}).get("paper_details") or {}
        for sec in audit_secs:
            if sec.document_type == "audit" and sec.section_key in fresh_audit:
                sec.content = fresh_audit[sec.section_key]
            elif sec.document_type == "question_paper":
                if sec.section_key == "questions" and paper.questions:
                    sec.content = paper.questions
                elif sec.section_key == "blueprint" and isinstance(sec.content, dict):
                    bp = dict(sec.content)
                    bp["target_marks"] = paper.total_marks or bp.get("target_marks") or 20
                    sec.content = bp
                elif sec.section_key == "header_details" and isinstance(sec.content, dict):
                    hd = dict(sec.content)
                    hd["max_marks"] = paper.total_marks or hd.get("max_marks") or 20
                    if p_details.get("exam_name") or paper.exam_type:
                        hd["exam_name"] = p_details.get("exam_name") or paper.exam_type
                    if p_details.get("duration") or paper.duration:
                        hd["duration"] = p_details.get("duration") or paper.duration
                    sec.content = hd
        db.commit()

    return {
        "status": "finalized",
        "paper_id": str(paper.id),
        "version": paper.version,
        "audit_data_fed": True,
        "audit_summary": {
            "total_questions": len(paper.questions),
            "modules_covered": len(audit_data.get("module_weights", [])),
            "compliance_checked": len(audit_data.get("compliance_remarks", [])),
            "findings_count": len(audit_data.get("audit_findings", [])),
        },
    }


_DOCX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _serve_live_paper_docx(
    db: Session,
    paper: QuestionPaper,
    course: Course,
    user: User,
    allow_blanks: bool = False,
) -> StreamingResponse:
    """Validates blanks/approval, builds Question Paper DOCX in memory, and streams with short safe filename."""
    questions = paper.questions if paper else []
    struct = (paper.structure_settings if paper else {}) or {}
    p_details = struct.get("paper_details") or {}

    unapproved_or_flagged = []
    for q in questions:
        q_label = f"Q{q.get('question_number', 1)}({q.get('sub_letter', 'A')})"
        q_text = str(q.get("question_text", ""))
        if (
            q.get("needs_faculty_edit")
            or q.get("status") == "flagged"
            or "[Needs Faculty" in q_text
            or "INSUFFICIENT" in q_text.upper()
            or q.get("status") != "approved"
        ):
            unapproved_or_flagged.append(q_label)
    if unapproved_or_flagged and not allow_blanks:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot export question paper: {len(unapproved_or_flagged)} question(s) are flagged, contain placeholders, or are unapproved ({', '.join(unapproved_or_flagged)}). All questions must be verified and approved before DOCX export.",
        )

    paper_dict = build_paper_payload_from_db(db, course, paper) if (paper and course) else {
        "course_name": p_details.get("subject") or "Course Name",
        "course_code": p_details.get("course_code") or "",
        "department": p_details.get("department") or "",
        "semester": p_details.get("semester") or "",
        "exam_type": p_details.get("exam_type") or (paper.exam_type if paper else "MSE-2"),
        "exam_date": p_details.get("exam_date") or (paper.exam_date if paper else ""),
        "duration": p_details.get("duration") or (paper.duration if paper else ""),
        "total_marks": p_details.get("total_marks") or (paper.total_marks if paper else 20),
        "questions": questions,
        "structure_settings": struct,
        "course_outcomes": [],
    }

    docx_bytes = generate_question_paper_docx_bytes(paper_dict)
    filenames = get_studio_bundle_filenames(course, paper) if (paper and course) else {
        "paper_filename": "Question_Paper.docx"
    }
    filename = filenames["paper_filename"]

    if paper:
        paper.status = "Exported"
        db.commit()

    log_activity_event(
        db=db,
        user_id=user.id,
        event_type="download",
        course_id=course.id if course else None,
        metadata={"description": f"Downloaded Question Paper {filename}"},
    )

    return StreamingResponse(
        io.BytesIO(docx_bytes),
        media_type=_DOCX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _serve_live_paper_audit_docx(
    db: Session,
    paper: QuestionPaper,
    course: Course,
    user: User,
) -> StreamingResponse:
    """Computes live audit from current paper state in memory and streams with short safe filename."""
    if not paper or not (paper.questions or []):
        raise HTTPException(status_code=400, detail="Cannot generate audit: question paper has no questions.")

    audit_data = build_live_audit_for_paper(db, paper, course)
    filenames = get_studio_bundle_filenames(course, paper)
    audit_bytes = generate_audit_docx_bytes(audit_data)

    log_activity_event(
        db=db,
        user_id=user.id,
        event_type="download",
        course_id=course.id,
        metadata={"description": f"Downloaded Question Paper Audit {filenames['audit_filename']}"},
    )
    return StreamingResponse(
        io.BytesIO(audit_bytes),
        media_type=_DOCX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filenames["audit_filename"]}"'},
    )


async def _serve_live_paper_bundle_zip(
    db: Session,
    paper: QuestionPaper,
    course: Course,
) -> StreamingResponse:
    """Builds Paper + Audit ZIP completely in memory with short safe filenames and streams it."""
    if not paper or not (paper.questions or []):
        raise HTTPException(status_code=400, detail="Generate or add questions before exporting Paper + Audit bundle.")
    filenames = get_studio_bundle_filenames(course, paper)
    paper_payload = build_paper_payload_from_db(db, course, paper)
    audit_payload = build_live_audit_for_paper(db, paper, course)

    zip_bytes = await run_in_threadpool(
        build_paper_and_audit_zip_bytes,
        paper_payload,
        audit_payload,
        filenames["paper_filename"],
        filenames["audit_filename"],
    )
    return StreamingResponse(
        io.BytesIO(zip_bytes),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filenames["zip_filename"]}"'},
    )


@router.get("/{course_id}/download")
def download_question_paper_docx(
    course_id: uuid.UUID,
    allow_blanks: bool = False,
    paper_id: Optional[uuid.UUID] = Query(None),
    exam_type: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Exports question paper in exact VIT format (.docx). Blocks download if flagged questions exist unless allow_blanks=True."""
    paper, course = _resolve_paper(db, course_id, user, paper_id=paper_id, exam_type=exam_type)
    return _serve_live_paper_docx(db, paper, course, user, allow_blanks=allow_blanks)


@router.get("/{course_id}/download-audit")
def download_course_paper_audit_docx(
    course_id: uuid.UUID,
    paper_id: Optional[uuid.UUID] = Query(None),
    exam_type: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Exports live Question Paper Audit DOCX built directly from the current saved paper."""
    paper, course = _resolve_paper(db, course_id, user, paper_id=paper_id, exam_type=exam_type)
    return _serve_live_paper_audit_docx(db, paper, course, user)


@router.post("/{course_id}/download-bundle-job")
def start_course_paper_bundle_job(
    course_id: uuid.UUID,
    paper_id: Optional[uuid.UUID] = Query(None),
    exam_type: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Starts async Paper + Audit ZIP generation job for Studio."""
    paper, course = _resolve_paper(db, course_id, user, paper_id=paper_id, exam_type=exam_type)
    if not paper or not (paper.questions or []):
        raise HTTPException(status_code=400, detail="Generate or add questions before exporting Paper + Audit bundle.")
    job = start_paper_audit_bundle_job(
        paper_id=str(paper.id),
        course_id=str(course.id),
        user_id=str(user.id),
    )
    return job.to_dict()


@router.get("/{course_id}/download-bundle")
async def download_course_paper_bundle_sync(
    course_id: uuid.UUID,
    paper_id: Optional[uuid.UUID] = Query(None),
    exam_type: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Direct Studio ZIP download containing <CourseCode>_<Exam>_Paper.docx and _Audit.docx."""
    paper, course = _resolve_paper(db, course_id, user, paper_id=paper_id, exam_type=exam_type)
    return await _serve_live_paper_bundle_zip(db, paper, course)


# ===========================================================================
# QUESTION PAPERS LIBRARY ENDPOINTS (/api/question-papers)
# ===========================================================================

@papers_router.get("")
@router.get("/library/list")
def list_question_papers(
    course_id: Optional[uuid.UUID] = None,
    status: Optional[str] = None,
    search: Optional[str] = None,
    sort_by: str = "date_desc",  # date_desc, date_asc, title_asc, marks_desc
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Lists question papers owned by the faculty with filtering and search."""
    query = (
        db.query(QuestionPaper, Course)
        .join(Course, QuestionPaper.course_id == Course.id)
        .filter(Course.user_id == user.id)
    )
    if course_id:
        query = query.filter(QuestionPaper.course_id == course_id)
    if status and status.lower() != "all":
        query = query.filter(func.lower(QuestionPaper.status) == status.lower())
    if search and search.strip():
        term = f"%{search.strip().lower()}%"
        query = query.filter(
            func.lower(QuestionPaper.title).like(term)
            | func.lower(Course.course_name).like(term)
            | func.lower(Course.course_code).like(term)
            | func.lower(QuestionPaper.exam_type).like(term)
        )

    if sort_by == "date_asc":
        query = query.order_by(QuestionPaper.updated_at.asc())
    elif sort_by == "title_asc":
        query = query.order_by(QuestionPaper.title.asc())
    elif sort_by == "marks_desc":
        query = query.order_by(QuestionPaper.total_marks.desc())
    else:
        query = query.order_by(QuestionPaper.updated_at.desc())

    records = query.all()
    out = []
    for paper, course in records:
        qs = paper.questions or []
        approved_count = sum(1 for q in qs if q.get("status") == "approved")
        flagged_count = sum(
            1 for q in qs
            if q.get("needs_faculty_edit")
            or q.get("status") == "flagged"
            or "[Needs Faculty" in str(q.get("question_text", ""))
            or "INSUFFICIENT" in str(q.get("question_text", "")).upper()
        )
        title = paper.title or f"{course.course_name} - {paper.exam_type} - {paper.exam_date or 'Draft'}"
        out.append({
            "id": str(paper.id),
            "title": title,
            "course_id": str(paper.course_id),
            "course_name": course.course_name,
            "course_code": course.course_code,
            "department": (course.department or course.program) if course else "",
            "semester": str(course.semester) if course and course.semester is not None else "",
            "exam_type": paper.exam_type,
            "exam_date": paper.exam_date or "",
            "duration": paper.duration or "",
            "total_marks": paper.total_marks or 20,
            "status": paper.status or "Draft",
            "version": paper.version or 1,
            "source_files": paper.source_files or [],
            "questions_count": len(qs),
            "approved_count": approved_count,
            "flagged_count": flagged_count,
            "created_at": paper.created_at.isoformat() if paper.created_at else None,
            "updated_at": paper.updated_at.isoformat() if paper.updated_at else None,
        })
    return out


@router.get("/export-jobs/{job_id}")
@papers_router.get("/export-jobs/{job_id}")
def get_paper_bundle_export_job_status(
    job_id: str,
    user: User = Depends(get_current_user),
):
    """Polls async Paper + Audit ZIP export job status."""
    job = get_paper_bundle_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Export job not found")
    if str(job.user_id) != str(user.id):
        raise HTTPException(status_code=403, detail="Access denied for export job")
    return job.to_dict()


@router.get("/export-jobs/{job_id}/download")
@papers_router.get("/export-jobs/{job_id}/download")
def download_paper_bundle_export_job_zip(
    job_id: str,
    user: User = Depends(get_current_user),
):
    """Streams the completed in-memory Paper + Audit ZIP artifact produced by an async export job."""
    job = get_paper_bundle_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Export job not found")
    if str(job.user_id) != str(user.id):
        raise HTTPException(status_code=403, detail="Access denied for export job")
    zip_bytes = get_paper_bundle_zip_bytes(job_id)
    if job.status != "complete" or not zip_bytes:
        raise HTTPException(status_code=409, detail=f"Export job is not ready yet (status: {job.status})")
    fname = job.zip_filename or "Paper_Audit_Bundle.zip"
    return StreamingResponse(
        io.BytesIO(zip_bytes),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@papers_router.get("/{paper_id}")
@router.get("/library/{paper_id}")
def get_question_paper_by_id(
    paper_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Retrieves full details of a specific question paper version."""
    paper = _assert_paper_owner(db, paper_id, user)
    course = db.get(Course, paper.course_id)
    return {
        "id": str(paper.id),
        "title": paper.title or f"{course.course_name if course else 'Course'} - {paper.exam_type} - {paper.exam_date or 'Draft'}",
        "course_id": str(paper.course_id),
        "course_name": course.course_name if course else "Course Name",
        "course_code": course.course_code if course else "",
        "department": (course.department or course.program) if course else "",
        "semester": str(course.semester) if course and course.semester is not None else "",
        "exam_type": paper.exam_type,
        "exam_date": paper.exam_date or "",
        "duration": paper.duration or "",
        "total_marks": paper.total_marks or 20,
        "status": paper.status or "Draft",
        "version": paper.version or 1,
        "structure_settings": paper.structure_settings or {},
        "questions": paper.questions or [],
        "source_files": paper.source_files or [],
        "audit_data": paper.audit_data or {},
        "created_at": paper.created_at.isoformat() if paper.created_at else None,
        "updated_at": paper.updated_at.isoformat() if paper.updated_at else None,
    }


@papers_router.put("/{paper_id}")
@router.put("/library/{paper_id}")
def update_question_paper_by_id(
    paper_id: uuid.UUID,
    payload: Dict[str, Any],
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Updates a question paper. If already exported, creates a new version instead."""
    paper = _assert_paper_owner(db, paper_id, user)
    course = db.get(Course, paper.course_id)

    is_new_version = False
    if paper.status == "Exported":
        paper = _create_new_paper_version(db, paper, user)
        is_new_version = True

    if "title" in payload:
        paper.title = payload["title"]
    if "exam_date" in payload:
        paper.exam_date = payload["exam_date"]
    if "duration" in payload:
        paper.duration = payload["duration"]
    if "total_marks" in payload:
        paper.total_marks = payload["total_marks"]
    if "structure_settings" in payload:
        paper.structure_settings = payload["structure_settings"]
    if "questions" in payload:
        paper.questions = payload["questions"]
        paper.status = _compute_paper_status(payload["questions"], "Draft")

    db.commit()
    db.refresh(paper)

    return {
        "status": "updated",
        "id": str(paper.id),
        "version": paper.version,
        "title": paper.title,
        "is_new_version": is_new_version,
    }


@papers_router.post("/{paper_id}/duplicate")
@router.post("/library/{paper_id}/duplicate")
def duplicate_question_paper_endpoint(
    paper_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Duplicates a paper as a new version."""
    paper = _assert_paper_owner(db, paper_id, user)
    course = db.get(Course, paper.course_id)
    course_name = course.course_name if course else "Course"

    max_v = (
        db.query(func.max(QuestionPaper.version))
        .filter(QuestionPaper.course_id == paper.course_id, QuestionPaper.exam_type == paper.exam_type)
        .scalar()
    ) or paper.version or 1
    new_version = max_v + 1

    new_paper = QuestionPaper(
        user_id=user.id,
        course_id=paper.course_id,
        title=f"{course_name} - {paper.exam_type} - {paper.exam_date or 'Draft'} (v{new_version})",
        exam_type=paper.exam_type,
        exam_date=paper.exam_date,
        duration=paper.duration,
        total_marks=paper.total_marks,
        version=new_version,
        status="Draft",
        structure_settings=copy.deepcopy(paper.structure_settings or {}),
        questions=copy.deepcopy(paper.questions or []),
        source_files=copy.deepcopy(paper.source_files or []),
        audit_data=copy.deepcopy(paper.audit_data or {}),
    )
    db.add(new_paper)
    db.commit()
    db.refresh(new_paper)

    return {
        "status": "duplicated",
        "id": str(new_paper.id),
        "version": new_paper.version,
        "title": new_paper.title,
    }


@papers_router.delete("/{paper_id}")
@router.delete("/library/{paper_id}")
def delete_question_paper_endpoint(
    paper_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Deletes a question paper version."""
    paper = _assert_paper_owner(db, paper_id, user)
    db.delete(paper)
    db.commit()
    return {"status": "deleted", "id": str(paper_id)}


@papers_router.get("/{paper_id}/download-docx")
@router.get("/library/{paper_id}/download-docx")
def download_specific_paper_docx(
    paper_id: uuid.UUID,
    allow_blanks: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Exports specific question paper in exact VIT format (.docx) in memory with short safe filename."""
    paper = _assert_paper_owner(db, paper_id, user)
    course = db.get(Course, paper.course_id)
    return _serve_live_paper_docx(db, paper, course, user, allow_blanks=allow_blanks)


@papers_router.get("/{paper_id}/download-audit")
@router.get("/library/{paper_id}/download-audit")
def download_specific_paper_audit_docx(
    paper_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Downloads a live Question Paper Audit DOCX built directly from the specified paper's current saved state."""
    paper = _assert_paper_owner(db, paper_id, user)
    course = db.get(Course, paper.course_id)
    if not course:
        raise HTTPException(status_code=404, detail="Associated course not found")
    return _serve_live_paper_audit_docx(db, paper, course, user)


@papers_router.post("/{paper_id}/download-bundle-job")
@router.post("/library/{paper_id}/download-bundle-job")
def start_specific_paper_bundle_job(
    paper_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Starts async Paper + Audit ZIP generation job for a specific saved paper."""
    paper = _assert_paper_owner(db, paper_id, user)
    course = db.get(Course, paper.course_id)
    if not course:
        raise HTTPException(status_code=404, detail="Associated course not found")
    if not (paper.questions or []):
        raise HTTPException(status_code=400, detail="Paper has no saved questions yet.")
    job = start_paper_audit_bundle_job(
        paper_id=str(paper.id),
        course_id=str(course.id),
        user_id=str(user.id),
    )
    return job.to_dict()


@papers_router.get("/{paper_id}/download-bundle")
@router.get("/library/{paper_id}/download-bundle")
async def download_specific_paper_bundle_zip(
    paper_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Streams a single in-memory ZIP containing both the customized Question Paper and its live Audit DOCX."""
    paper = _assert_paper_owner(db, paper_id, user)
    course = db.get(Course, paper.course_id)
    if not course:
        raise HTTPException(status_code=404, detail="Associated course not found")
    return await _serve_live_paper_bundle_zip(db, paper, course)


@papers_router.get("/{paper_id}/download-model-answers")
@router.get("/library/{paper_id}/download-model-answers")
def download_specific_model_answers_docx(
    paper_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Exports official Faculty Model Answers & Marking Scheme (separate file, faculty only)."""
    paper = _assert_paper_owner(db, paper_id, user)
    course = db.get(Course, paper.course_id)

    questions = paper.questions or []
    struct = paper.structure_settings or {}
    p_details = struct.get("paper_details") or {}

    paper_dict = {
        "course_name": p_details.get("subject") or (course.course_name if course else "Course Name"),
        "course_code": p_details.get("course_code") or (course.course_code if course else ""),
        "department": p_details.get("department") or ((course.department or course.program) if course else ""),
        "semester": p_details.get("semester") or (str(course.semester) if course and course.semester is not None else ""),
        "exam_type": p_details.get("exam_type") or paper.exam_type or "MSE-2",
        "exam_date": p_details.get("exam_date") or paper.exam_date or "",
        "duration": p_details.get("duration") or paper.duration or "",
        "total_marks": p_details.get("total_marks") or paper.total_marks or 20,
        "questions": questions,
    }

    path = generate_model_answers_docx(paper_dict)

    course_code = p_details.get("course_code") or (course.course_code if course else "")
    exam_type = p_details.get("exam_type") or (paper.exam_type if paper else "")

    try:
        filename = get_model_answers_filename(course_code, exam_type, version=paper.version if paper else None)
    except ValueError as ve:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot download Model Answers: {str(ve)} Please specify Course Code and Exam Type.",
        )

    return FileResponse(
        path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=filename,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@papers_router.post("/{paper_id}/questions/{question_id}/regenerate")
def papers_regenerate_question(
    paper_id: uuid.UUID,
    question_id: str,
    payload: Optional[Dict[str, Any]] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return regenerate_single_question_endpoint(
        course_id=paper_id,
        question_id=question_id,
        payload=payload,
        paper_id=paper_id,
        db=db,
        user=user,
    )


@papers_router.put("/{paper_id}/questions/{question_id}/approve")
def papers_approve_question(
    paper_id: uuid.UUID,
    question_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return approve_question_endpoint(
        course_id=paper_id,
        question_id=question_id,
        paper_id=paper_id,
        db=db,
        user=user,
    )


@papers_router.put("/{paper_id}/questions/{question_id}")
def papers_update_question(
    paper_id: uuid.UUID,
    question_id: str,
    payload: Dict[str, Any],
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return update_single_question(
        course_id=paper_id,
        question_id=question_id,
        payload=payload,
        paper_id=paper_id,
        db=db,
        user=user,
    )


@papers_router.put("/{paper_id}/approve-all")
def papers_approve_all(
    paper_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return approve_all_questions_endpoint(
        course_id=paper_id,
        paper_id=paper_id,
        db=db,
        user=user,
    )


@papers_router.post("/{paper_id}/finalize")
def papers_finalize(
    paper_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return finalize_question_paper(
        course_id=paper_id,
        paper_id=paper_id,
        db=db,
        user=user,
    )

