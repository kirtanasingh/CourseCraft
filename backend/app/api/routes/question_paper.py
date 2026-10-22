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
from app.models.question_paper import QuestionPaper, ReferenceMaterial
from app.models.aap_section import AAPSection
from app.models.user import User
from app.services.assembly_service import build_context_from_db
from app.services.export_service import generate_question_paper_docx
from app.services.question_paper_service import (
    generate_questions_for_paper,
    prepare_audit_feed_from_paper,
    validate_paper_structure,
)
from app.services.reference_material_service import process_material_file
from app.services.analytics_service import log_activity_event

router = APIRouter(prefix="/question-paper", tags=["question-paper"])

UPLOAD_DIR = Path("storage") / "reference_materials"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def _assert_course_owner(db: Session, course_id: uuid.UUID, user: User) -> Course:
    course = db.get(Course, course_id)
    if not course or course.user_id != user.id:
        raise HTTPException(status_code=404, detail="Course not found")
    return course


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
    """Saves paper structure settings with validation of totals and categories."""
    course = _assert_course_owner(db, course_id, user)
    exam_type = payload.get("exam_type", "MSE-2")
    structure = payload.get("structure_settings", {})
    
    validation = validate_paper_structure(structure)

    paper = (
        db.query(QuestionPaper)
        .filter(QuestionPaper.course_id == course_id, QuestionPaper.exam_type == exam_type)
        .first()
    )
    if not paper:
        paper = QuestionPaper(
            course_id=course_id,
            exam_type=exam_type,
            exam_date=payload.get("exam_date", "05/10/2026"),
            duration=payload.get("duration", "45 min"),
            total_marks=payload.get("total_marks", 20),
            structure_settings=structure,
            status="draft",
        )
        db.add(paper)
    else:
        paper.exam_date = payload.get("exam_date", paper.exam_date)
        paper.duration = payload.get("duration", paper.duration)
        paper.total_marks = payload.get("total_marks", paper.total_marks)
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

    materials = db.query(ReferenceMaterial).filter(ReferenceMaterial.course_id == course_id, ReferenceMaterial.status == "ready").all()
    all_chunks = []
    for m in materials:
        if m.chunks:
            all_chunks.extend(m.chunks)

    sections = db.query(AAPSection).filter(AAPSection.course_id == course_id).all()
    context = build_context_from_db(course, sections)

    generated = generate_questions_for_paper(
        course_name=course.course_name,
        settings_dict=structure,
        all_chunks=all_chunks,
        course_context=context,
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
            exam_date=payload.get("exam_date", "05/10/2026"),
            duration=payload.get("duration", "45 min"),
            total_marks=payload.get("total_marks", 20),
            structure_settings=structure,
            questions=generated,
            status="generated",
        )
        db.add(paper)
    else:
        paper.questions = generated
        paper.status = "generated"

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
            q.update(payload)
        updated.append(q)

    if not found:
        raise HTTPException(status_code=404, detail="Question ID not found")

    paper.questions = updated
    db.commit()
    return {"status": "updated", "question": payload}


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
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Exports question paper in exact VIT format (.docx)."""
    course = _assert_course_owner(db, course_id, user)
    paper = db.query(QuestionPaper).filter(QuestionPaper.course_id == course_id).order_by(QuestionPaper.updated_at.desc()).first()
    
    questions = paper.questions if paper else []
    paper_dict = {
        "course_name": course.course_name,
        "course_code": course.course_code or "PE-6",
        "department": course.department or "INFT",
        "semester": course.semester or "VII",
        "exam_type": paper.exam_type if paper else "MSE-2",
        "exam_date": paper.exam_date if paper else "05/10/2026",
        "duration": paper.duration if paper else "45 min",
        "total_marks": paper.total_marks if paper else 20,
        "questions": questions,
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
