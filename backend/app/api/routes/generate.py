"""
POST /generate/{course_id}          enqueue the Celery task, returns job_id immediately
GET  /generate/progress/{job_id}    SSE stream of progress until status is complete/failed
"""

import asyncio
import json
import uuid

from fastapi.responses import FileResponse
from app.models.aap_section import AAPSection
from app.services.assembly_service import build_context_from_db
from app.services.export_service import generate_aap_docx

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.user import User
from app.models.course import Course
from app.models.generation_job import GenerationJob
from app.tasks.generation_tasks import generate_aap_task
from app.services.analytics_service import log_activity_event

router = APIRouter(prefix="/generate", tags=["generate"])

POLL_INTERVAL_SECONDS = 1.5


def _assert_owns_course(db: Session, course_id: uuid.UUID, user: User) -> Course:
    course = db.get(Course, course_id)
    if not course or course.user_id != user.id:
        raise HTTPException(status_code=404, detail="Course not found")
    return course


def _get_owned_job(db: Session, job_id: uuid.UUID, user: User) -> GenerationJob:
    job = db.get(GenerationJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    course = db.get(Course, job.course_id)
    if not course or course.user_id != user.id:
        raise HTTPException(status_code=404, detail="Job not found")

    return job


@router.post("/{course_id}")
def start_generation(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _assert_owns_course(db, course_id, user)

    # A generation is a background job, not a page-bound request. Reuse an
    # already queued/running job so refreshes, back navigation, or double
    # clicks never restart the pipeline at A1 or spend the Groq budget twice.
    active_job = (
        db.query(GenerationJob)
        .filter(
            GenerationJob.course_id == course_id,
            GenerationJob.status.in_(["queued", "running"]),
        )
        .order_by(GenerationJob.created_at.desc())
        .first()
    )
    if active_job:
        return {"job_id": active_job.id, "status": active_job.status}

    job = GenerationJob(course_id=course_id, status="queued", progress={})
    db.add(job)
    db.commit()
    db.refresh(job)

    generate_aap_task.delay(job_id=str(job.id), course_id=str(course_id))

    return {"job_id": job.id, "status": job.status}


@router.get("/progress/{job_id}")
async def generation_progress(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Server-Sent Events stream. Polls the generation_jobs row (cheap — it's
    a single-row PK lookup) and pushes an event whenever status/progress
    changes, closing the stream once the job reaches complete/failed."""

    _get_owned_job(db, job_id, user)

    async def event_stream():
        last_payload = None
        while True:
            job = db.get(GenerationJob, job_id)
            if not job:
                yield f"event: error\ndata: {json.dumps({'error': 'job not found'})}\n\n"
                return

            payload = {
                "status": job.status,
                "current_agent": job.current_agent,
                "progress": job.progress,
            }

            if payload != last_payload:
                yield f"data: {json.dumps(payload)}\n\n"
                last_payload = payload

            if job.status in ("complete", "failed"):
                return

            await asyncio.sleep(POLL_INTERVAL_SECONDS)
            db.expire(job)  # force a fresh read next loop, not the cached row

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get("/status/{job_id}")
def generation_status(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Authenticated JSON status for browser polling.

    EventSource cannot attach the app's bearer token, so the dashboard uses
    this endpoint for the same live job data without weakening authentication.
    """
    job = _get_owned_job(db, job_id, user)
    return {
        "status": job.status,
        "current_agent": job.current_agent,
        "progress": job.progress or {},
    }

@router.get("/{course_id}/download")
def download_aap(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = _assert_owns_course(db, course_id, user)
    sections = db.query(AAPSection).filter(AAPSection.course_id == course_id).all()
    if not sections:
        raise HTTPException(status_code=404, detail="No sections generated for this course yet")

    pending = [s.section_key for s in sections if not (s.approved or s.status == "approved")]
    if pending:
        raise HTTPException(
            status_code=409,
            detail={"message": "All sections must be approved before download", "pending_sections": pending},
        )

    context = build_context_from_db(course, sections)
    path = generate_aap_docx(context)

    log_activity_event(
        db=db,
        user_id=user.id,
        event_type="download",
        course_id=course_id,
        metadata={"description": f"Downloaded AAP document for {course.course_code or 'course'}"},
    )

    return FileResponse(
        path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=f"{course.course_code or 'course'}_AAP.docx",
    )


@router.get("/{course_id}/documents/missing-data")
def check_documents_missing_data(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Pre-flight check across all 5 course documents returning missing fields and warnings."""
    course = _assert_owns_course(db, course_id, user)
    sections = db.query(AAPSection).filter(AAPSection.course_id == course_id).all()
    context = build_context_from_db(course, sections)
    return get_missing_data_report(context)


@router.post("/{course_id}/documents/bundle")
def generate_all_course_documents_endpoint(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Generates all 5 course documents (AAP, Handbook, Detailed Syllabus, Audit, Question Paper) and a unified ZIP."""
    from app.services.export_service import generate_course_documents_bundle
    from app.models.question_paper import QuestionPaper

    course = _assert_owns_course(db, course_id, user)
    sections = db.query(AAPSection).filter(AAPSection.course_id == course_id).all()
    context = build_context_from_db(course, sections)

    paper = db.query(QuestionPaper).filter(QuestionPaper.course_id == course_id).order_by(QuestionPaper.updated_at.desc()).first()
    paper_dict = {
        "course_name": course.course_name,
        "course_code": course.course_code or "course",
        "semester": course.semester or "VII",
        "department": course.department or "INFT",
        "questions": paper.questions if paper else [],
        "total_marks": paper.total_marks if paper else 20,
        "course_outcomes": context.get("course_outcomes", []),
    }
    audit_dict = paper.audit_data if (paper and paper.audit_data) else {
        "course": {"course_name": course.course_name, "course_code": course.course_code},
        "total_marks": paper.total_marks if paper else 20,
        "course_outcomes": context.get("course_outcomes", []),
    }

    result = generate_course_documents_bundle(context, paper_dict, audit_dict)
    return {
        "status": "success",
        "message": "All 5 course documents generated successfully",
        "files": {k: Path(v).name for k, v in result["files"].items()},
        "zip_filename": Path(result["zip_path"]).name,
    }


@router.get("/{course_id}/documents/download/{doc_type}")
def download_single_document(
    course_id: uuid.UUID,
    doc_type: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Downloads an individual generated document (.docx) by doc_type."""
    from app.services.export_service import (
        generate_aap_docx,
        generate_handbook_docx,
        generate_detailed_syllabus_docx,
        generate_audit_docx,
        generate_question_paper_docx,
    )
    from app.models.question_paper import QuestionPaper

    course = _assert_owns_course(db, course_id, user)
    sections = db.query(AAPSection).filter(AAPSection.course_id == course_id).all()
    context = build_context_from_db(course, sections)
    safe_code = course.course_code or "course"

    paper = db.query(QuestionPaper).filter(QuestionPaper.course_id == course_id).order_by(QuestionPaper.updated_at.desc()).first()

    if doc_type == "aap":
        path = generate_aap_docx(context)
        filename = f"{safe_code}_AAP.docx"
    elif doc_type == "handbook":
        path = generate_handbook_docx(context)
        filename = f"{safe_code}_Lecturer_Handbook.docx"
    elif doc_type == "detailed_syllabus":
        path = generate_detailed_syllabus_docx(context)
        filename = f"{safe_code}_Detailed_Syllabus.docx"
    elif doc_type == "audit":
        audit_dict = paper.audit_data if (paper and paper.audit_data) else {
            "course": {"course_name": course.course_name, "course_code": course.course_code},
            "total_marks": paper.total_marks if paper else 20,
            "course_outcomes": context.get("course_outcomes", []),
        }
        path = generate_audit_docx(audit_dict)
        filename = f"{safe_code}_Question_Paper_Audit.docx"
    elif doc_type == "question_paper":
        paper_dict = {
            "course_name": course.course_name,
            "course_code": course.course_code or "course",
            "semester": course.semester or "VII",
            "department": course.department or "INFT",
            "questions": paper.questions if paper else [],
            "total_marks": paper.total_marks if paper else 20,
            "course_outcomes": context.get("course_outcomes", []),
        }
        path = generate_question_paper_docx(paper_dict)
        filename = f"{safe_code}_Question_Paper.docx"
    else:
        raise HTTPException(status_code=400, detail=f"Invalid document type: {doc_type}")

    log_activity_event(
        db=db,
        user_id=user.id,
        event_type="download",
        course_id=course_id,
        metadata={"description": f"Downloaded {doc_type.replace('_', ' ')} for {course.course_code or 'course'}"},
    )

    return FileResponse(
        path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=filename,
    )


@router.get("/{course_id}/documents/download-all")
def download_all_documents_zip(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Downloads all 5 documents in a single unified ZIP archive."""
    from app.services.export_service import generate_course_documents_bundle
    from app.models.question_paper import QuestionPaper

    course = _assert_owns_course(db, course_id, user)
    sections = db.query(AAPSection).filter(AAPSection.course_id == course_id).all()
    context = build_context_from_db(course, sections)

    paper = db.query(QuestionPaper).filter(QuestionPaper.course_id == course_id).order_by(QuestionPaper.updated_at.desc()).first()
    paper_dict = {
        "course_name": course.course_name,
        "course_code": course.course_code or "course",
        "semester": course.semester or "VII",
        "department": course.department or "INFT",
        "questions": paper.questions if paper else [],
        "total_marks": paper.total_marks if paper else 20,
        "course_outcomes": context.get("course_outcomes", []),
    }
    audit_dict = paper.audit_data if (paper and paper.audit_data) else {
        "course": {"course_name": course.course_name, "course_code": course.course_code},
        "total_marks": paper.total_marks if paper else 20,
        "course_outcomes": context.get("course_outcomes", []),
    }

    result = generate_course_documents_bundle(context, paper_dict, audit_dict)
    safe_code = course.course_code or "course"

    log_activity_event(
        db=db,
        user_id=user.id,
        event_type="download",
        course_id=course_id,
        metadata={"description": f"Downloaded complete 5-document bundle for {course.course_code or 'course'}"},
    )

    return FileResponse(
        result["zip_path"],
        media_type="application/zip",
        filename=f"{safe_code}_VIT_Course_Documents.zip",
    )