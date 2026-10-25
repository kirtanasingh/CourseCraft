import io
import json
import shutil
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.course import Course
from app.models.question_paper import QuestionPaper, ReferenceMaterial, QuestionPaperWorkflowDraft
from app.models.aap_section import AAPSection
from app.models.user import User
from app.services.assembly_service import build_context_from_db
from app.services.export_service import generate_question_paper_docx
from app.services.question_paper_service import (
    generate_questions_for_paper,
    prepare_audit_feed_from_paper,
    regenerate_single_question,
    validate_paper_structure,
)
from app.services.question_types_service import get_question_types_for_module
from app.services.question_generation_job_service import start_question_generation_job, get_generation_job
from app.services.reference_material_service import process_material_file
from app.services.question_paper_job_service import start_material_analysis_job, get_question_paper_job
from app.services.analytics_service import log_activity_event

router = APIRouter(prefix="/question-paper", tags=["question-paper"])

UPLOAD_DIR = Path("storage") / "reference_materials"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024  # 50 MB
MAX_FILES_COUNT = 10
ALLOWED_EXTENSIONS = {".pdf", ".pptx", ".ppt"}


def _assert_course_owner(db: Session, course_id: uuid.UUID, user: User) -> Course:
    course = db.get(Course, course_id)
    if not course or course.user_id != user.id:
        raise HTTPException(status_code=404, detail="Course not found")
    return course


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
    course = _assert_course_owner(db, course_id, user)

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
        fname = f.filename or "uploaded_file"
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
                status_code=400,
                detail=f"File '{fname}' exceeds the 50 MB size limit ({file_size / (1024 * 1024):.1f} MB).",
            )

        dest_filename = f"{uuid.uuid4()}_{fname}"
        dest_path = UPLOAD_DIR / dest_filename
        with open(dest_path, "wb") as buffer:
            buffer.write(contents)

        material = ReferenceMaterial(
            course_id=course_id,
            session_id=sid,
            filename=fname,
            file_path=str(dest_path),
            file_type="slides" if ext in (".pptx", ".ppt") else "textbook",
            status="queued",
        )
        db.add(material)
        db.commit()
        db.refresh(material)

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
    if draft and draft.uploaded_files:
        for f in draft.uploaded_files:
            if isinstance(f, dict) and f.get("id"):
                try:
                    allowed_ids.append(uuid.UUID(str(f["id"])))
                except (ValueError, TypeError):
                    pass

    query = db.query(ReferenceMaterial).filter(
        ReferenceMaterial.course_id == course_id,
        ReferenceMaterial.status.in_(["complete", "ready", "partial"]),
    )

    if allowed_ids:
        query = query.filter(ReferenceMaterial.id.in_(allowed_ids))
    elif session_id:
        query = query.filter(ReferenceMaterial.session_id == session_id)
    elif draft and draft.session_id:
        query = query.filter(ReferenceMaterial.session_id == draft.session_id)
    else:
        return []

    return query.all()


def extract_chunks_from_materials(materials: List[ReferenceMaterial], session_id: Optional[str] = None) -> List[Dict[str, Any]]:
    all_chunks = []
    for m in materials:
        if m.chunks:
            for ch in m.chunks:
                ch_copy = dict(ch)
                ch_copy["material_id"] = str(m.id)
                ch_copy["filename"] = m.filename
                ch_copy["session_id"] = session_id or m.session_id or ""
                ch_copy["course_id"] = str(m.course_id)
                all_chunks.append(ch_copy)
    return all_chunks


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
    _assert_course_owner(db, course_id, user)

    try:
        mods = json.loads(modules_covered) if modules_covered else []
    except Exception:
        mods = [modules_covered] if modules_covered else []

    dest_filename = f"{uuid.uuid4()}_{file.filename}"
    dest_path = UPLOAD_DIR / dest_filename

    with open(dest_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    material = ReferenceMaterial(
        course_id=course_id,
        filename=file.filename,
        file_path=str(dest_path),
        file_type=file_type,
        modules_covered=mods,
        status="processing",
    )
    db.add(material)
    db.commit()
    db.refresh(material)

    try:
        chunks = process_material_file(dest_path, file_type, mods)
        material.chunks = chunks
        material.status = "ready"
        material.extracted_text = "\n\n".join([c["text"] for c in chunks[:10]])
    except Exception as e:
        material.status = "error"
        material.error_message = str(e)

    db.commit()
    db.refresh(material)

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


@router.get("/{course_id}/paper")
def get_or_create_paper(
    course_id: uuid.UUID,
    exam_type: str = Query("MSE-2"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Retrieves current question paper or returns default structure for the exam type."""
    course = _assert_course_owner(db, course_id, user)
    paper = (
        db.query(QuestionPaper)
        .filter(QuestionPaper.course_id == course_id, QuestionPaper.exam_type == exam_type)
        .order_by(QuestionPaper.created_at.desc())
        .first()
    )

    if paper:
        return {
            "id": str(paper.id),
            "course_id": str(paper.course_id),
            "exam_type": paper.exam_type,
            "exam_date": paper.exam_date,
            "duration": paper.duration,
            "total_marks": paper.total_marks,
            "status": paper.status,
            "structure_settings": paper.structure_settings or {},
            "questions": paper.questions or [],
            "audit_data": paper.audit_data or {},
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

    paper = (
        db.query(QuestionPaper)
        .filter(QuestionPaper.course_id == course_id, QuestionPaper.exam_type == exam_type)
        .first()
    )
    if not paper:
        paper = QuestionPaper(
            course_id=course_id,
            exam_type=exam_type,
            exam_date=paper_details.get("exam_date") or payload.get("exam_date", "05/10/2026"),
            duration=paper_details.get("duration") or payload.get("duration", "45 min"),
            total_marks=paper_details.get("total_marks") or payload.get("total_marks", 20),
            structure_settings=structure,
            status="draft",
        )
        db.add(paper)
    else:
        paper.exam_date = paper_details.get("exam_date") or payload.get("exam_date", paper.exam_date)
        paper.duration = paper_details.get("duration") or payload.get("duration", paper.duration)
        paper.total_marks = paper_details.get("total_marks") or payload.get("total_marks", paper.total_marks)
        paper.structure_settings = structure

    db.commit()
    db.refresh(paper)

    return {
        "id": str(paper.id),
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

    paper = (
        db.query(QuestionPaper)
        .filter(QuestionPaper.course_id == course_id, QuestionPaper.exam_type == exam_type)
        .first()
    )
    if not paper:
        paper = QuestionPaper(
            course_id=course_id,
            exam_type=exam_type,
            exam_date=paper_details.get("exam_date") or payload.get("exam_date", "05/10/2026"),
            duration=paper_details.get("duration") or payload.get("duration", "45 min"),
            total_marks=paper_details.get("total_marks") or payload.get("total_marks", 20),
            structure_settings=structure,
            questions=generated,
            status="generated",
        )
        db.add(paper)
    else:
        paper.questions = generated
        paper.status = "generated"
        if paper_details:
            paper.exam_date = paper_details.get("exam_date") or paper.exam_date
            paper.duration = paper_details.get("duration") or paper.duration
            paper.total_marks = paper_details.get("total_marks") or paper.total_marks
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
    structure = payload.get("structure_settings") or {}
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

    materials = get_scoped_reference_materials(db, course_id, user.id, session_id)
    all_chunks = extract_chunks_from_materials(materials)

    sections = db.query(AAPSection).filter(AAPSection.course_id == course_id).all()
    context = build_context_from_db(course, sections)

    job = start_question_generation_job(
        course_id=course_id,
        user_id=user.id,
        session_id=session_id,
        exam_type=exam_type,
        course_name=paper_details.get("subject") or course.course_name,
        structure_settings=structure,
        all_chunks=all_chunks,
        course_context=context,
    )

    return {
        "job_id": job.job_id,
        "status": job.status,
        "progress": job.progress,
        "message": job.current_message,
    }


@router.put("/{course_id}/questions/{question_id}")
def update_single_question(
    course_id: uuid.UUID,
    question_id: str,
    payload: Dict[str, Any],
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Edits text, Bloom level, CO, or marks of a specific question."""
    _assert_course_owner(db, course_id, user)
    paper = db.query(QuestionPaper).filter(QuestionPaper.course_id == course_id).order_by(QuestionPaper.updated_at.desc()).first()
    if not paper or not paper.questions:
        raise HTTPException(status_code=404, detail="No questions found for this paper")

    updated = []
    found = False
    for q in paper.questions:
        if q.get("id") == question_id:
            found = True
            q_copy = dict(q)
            q_copy.update(payload)
            # Faculty manual edit resolves flag and approves question
            q_copy["status"] = "approved"
            q_copy["needs_faculty_edit"] = False
            q_copy["flag_reason"] = ""
            updated.append(q_copy)
        else:
            updated.append(q)

    if not found:
        raise HTTPException(status_code=404, detail="Question ID not found")

    paper.questions = updated
    db.commit()

    draft = db.query(QuestionPaperWorkflowDraft).filter(
        QuestionPaperWorkflowDraft.course_id == course_id,
        QuestionPaperWorkflowDraft.user_id == user.id,
    ).first()
    if draft and draft.blueprint_config:
        b_cfg = dict(draft.blueprint_config)
        b_cfg["generated_questions"] = updated
        draft.blueprint_config = b_cfg
        db.commit()

    return {"status": "updated", "question": payload}


@router.post("/{course_id}/questions/{question_id}/regenerate")
def regenerate_single_question_endpoint(
    course_id: uuid.UUID,
    question_id: str,
    payload: Optional[Dict[str, Any]] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Regenerates a single question in-place: must differ from current and all other questions."""
    course = _assert_course_owner(db, course_id, user)
    paper = (
        db.query(QuestionPaper)
        .filter(QuestionPaper.course_id == course_id)
        .order_by(QuestionPaper.updated_at.desc())
        .first()
    )
    if not paper or not paper.questions:
        raise HTTPException(status_code=404, detail="No questions found for this paper")

    materials = get_scoped_reference_materials(db, course_id, user.id, session_id)
    all_chunks = extract_chunks_from_materials(materials)

    sections = db.query(AAPSection).filter(AAPSection.course_id == course_id).all()
    context = build_context_from_db(course, sections)

    updated_questions = list(paper.questions)
    try:
        new_q = regenerate_single_question(
            course_name=course.course_name,
            target_question_id=question_id,
            all_questions=updated_questions,
            all_chunks=all_chunks,
            session_id=session_id,
            course_context=context,
        )
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))

    paper.questions = updated_questions
    db.commit()

    draft = db.query(QuestionPaperWorkflowDraft).filter(
        QuestionPaperWorkflowDraft.course_id == course_id,
        QuestionPaperWorkflowDraft.user_id == user.id,
    ).first()
    if draft and draft.blueprint_config:
        b_cfg = dict(draft.blueprint_config)
        b_cfg["generated_questions"] = updated_questions
        draft.blueprint_config = b_cfg
        db.commit()

    return {"status": "regenerated", "question": new_q}


@router.put("/{course_id}/questions/{question_id}/approve")
def approve_question_endpoint(
    course_id: uuid.UUID,
    question_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Approves a single question in the review stage. Disallows approving flagged questions."""
    _assert_course_owner(db, course_id, user)
    paper = (
        db.query(QuestionPaper)
        .filter(QuestionPaper.course_id == course_id)
        .order_by(QuestionPaper.updated_at.desc())
        .first()
    )
    if not paper or not paper.questions:
        raise HTTPException(status_code=404, detail="No questions found for this paper")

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
            q_copy["status"] = "approved"
            q_copy["needs_faculty_edit"] = False
            q_copy["flag_reason"] = ""
            updated.append(q_copy)
        else:
            updated.append(q)

    if not found:
        raise HTTPException(status_code=404, detail="Question ID not found")

    paper.questions = updated
    db.commit()

    draft = db.query(QuestionPaperWorkflowDraft).filter(
        QuestionPaperWorkflowDraft.course_id == course_id,
        QuestionPaperWorkflowDraft.user_id == user.id,
    ).first()
    if draft and draft.blueprint_config:
        b_cfg = dict(draft.blueprint_config)
        b_cfg["generated_questions"] = updated
        draft.blueprint_config = b_cfg
        db.commit()

    return {"status": "approved", "question_id": question_id}


@router.put("/{course_id}/approve-all")
def approve_all_questions_endpoint(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Approves all verified questions in the paper, skipping flagged placeholder questions."""
    _assert_course_owner(db, course_id, user)
    paper = (
        db.query(QuestionPaper)
        .filter(QuestionPaper.course_id == course_id)
        .order_by(QuestionPaper.updated_at.desc())
        .first()
    )
    if not paper or not paper.questions:
        raise HTTPException(status_code=404, detail="No questions found for this paper")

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
    db.commit()

    draft = db.query(QuestionPaperWorkflowDraft).filter(
        QuestionPaperWorkflowDraft.course_id == course_id,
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
        "message": (
            f"Approved {approved_count} verified question(s). Skipped {skipped_flagged_count} flagged question(s) requiring faculty edit."
            if skipped_flagged_count
            else f"All {approved_count} questions approved."
        ),
    }


@router.post("/{course_id}/finalize")
def finalize_question_paper(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Finalizes question paper and pre-populates the Audit document data."""
    course = _assert_course_owner(db, course_id, user)
    paper = db.query(QuestionPaper).filter(QuestionPaper.course_id == course_id).order_by(QuestionPaper.updated_at.desc()).first()
    if not paper or not paper.questions:
        raise HTTPException(status_code=400, detail="Generate questions before finalizing paper")

    course_ctx = course.context_snapshot or {"course": {"course_name": course.course_name, "course_code": course.course_code}}
    audit_data = prepare_audit_feed_from_paper(
        {
            "questions": paper.questions,
            "total_marks": paper.total_marks,
        },
        course_ctx,
    )

    paper.status = "finalized"
    paper.audit_data = audit_data
    db.commit()

    return {
        "status": "finalized",
        "audit_data_fed": True,
        "audit_summary": {
            "total_questions": len(paper.questions),
            "modules_covered": len(audit_data.get("module_weights", [])),
            "compliance_checked": len(audit_data.get("compliance_remarks", [])),
        },
    }


@router.get("/{course_id}/download")
def download_question_paper_docx(
    course_id: uuid.UUID,
    allow_blanks: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Exports question paper in exact VIT format (.docx). Blocks download if flagged questions exist unless allow_blanks=True."""
    course = _assert_course_owner(db, course_id, user)
    paper = db.query(QuestionPaper).filter(QuestionPaper.course_id == course_id).order_by(QuestionPaper.updated_at.desc()).first()
    
    questions = paper.questions if paper else []
    struct = (paper.structure_settings if paper else {}) or {}
    p_details = struct.get("paper_details") or {}

    # DOCX export is blocked while any placeholder or flag remains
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
    if unapproved_or_flagged:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot export question paper: {len(unapproved_or_flagged)} question(s) are flagged, contain placeholders, or are unapproved ({', '.join(unapproved_or_flagged)}). All questions must be verified and approved before DOCX export.",
        )

    paper_dict = {
        "course_name": p_details.get("subject") or course.course_name,
        "course_code": p_details.get("course_code") or course.course_code or "PE-6",
        "department": p_details.get("department") or course.department or "INFT",
        "semester": p_details.get("semester") or course.semester or "VII",
        "exam_type": p_details.get("exam_type") or (paper.exam_type if paper else "MSE-2"),
        "exam_date": p_details.get("exam_date") or (paper.exam_date if paper else "05/10/2026"),
        "duration": p_details.get("duration") or (paper.duration if paper else "45 min"),
        "total_marks": p_details.get("total_marks") or (paper.total_marks if paper else 20),
        "questions": questions,
        "structure_settings": struct,
        "course_outcomes": (course.context_snapshot or {}).get("course_outcomes", []),
    }

    path = generate_question_paper_docx(paper_dict)

    log_activity_event(
        db=db,
        user_id=user.id,
        event_type="download",
        course_id=course_id,
        metadata={"description": f"Downloaded Question Paper for {course.course_code or 'course'}"},
    )

    return FileResponse(
        path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=f"{course.course_code or 'course'}_Question_Paper.docx",
    )
