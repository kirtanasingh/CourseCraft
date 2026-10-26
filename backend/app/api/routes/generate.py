"""
POST /generate/{course_id}          enqueue the Celery task, returns job_id immediately
GET  /generate/progress/{job_id}    SSE stream of progress until status is complete/failed
"""

import asyncio
import json
import logging
import uuid
from pathlib import Path

logger = logging.getLogger(__name__)

from fastapi.responses import FileResponse
from app.models.aap_section import AAPSection
from app.services.assembly_service import build_context_from_db, build_bundle_inputs
from app.services.export_service import generate_aap_docx, document_filename, describe_generation_error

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
        filename=document_filename(course.course_code or "course", "aap"),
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


from app.services.document_job_service import start_document_job, get_document_job
from app.services.docx_validation_service import validate_docx_file


@router.post("/{course_id}/documents/job")
def start_document_generation_job_endpoint(
    course_id: uuid.UUID,
    doc_type: str = "all",
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Starts asynchronous background generation of course document(s). Returns job_id immediately."""
    _assert_owns_course(db, course_id, user)
    job = start_document_job(course_id=course_id, user_id=user.id, doc_type=doc_type)
    return job.to_dict()


@router.get("/{course_id}/documents/job/{job_id}")
def get_document_generation_job_endpoint(
    course_id: uuid.UUID,
    job_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Polls live status and progress of a background document generation job."""
    _assert_owns_course(db, course_id, user)
    job = get_document_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Document job not found")
    return job.to_dict()


@router.post("/{course_id}/documents/bundle")
def generate_all_course_documents_endpoint(
    course_id: uuid.UUID,
    only: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Synchronous generation of the 5 course documents and the unified ZIP.

    Returns the generation summary (one entry per document with Generated/Failed and the real
    reason). `only` is a comma separated list of document keys to retry (e.g. only=aap,audit).
    """
    from app.services.export_service import generate_course_documents_bundle, DOCUMENT_SPECS

    course = _assert_owns_course(db, course_id, user)
    only_keys = None
    if only:
        only_keys = [k.strip() for k in only.split(",") if k.strip()]
        valid = {s[0] for s in DOCUMENT_SPECS}
        bad = [k for k in only_keys if k not in valid]
        if bad:
            raise HTTPException(status_code=400, detail=f"Unknown document type(s): {', '.join(bad)}")

    try:
        context, paper_dict, audit_dict = build_bundle_inputs(db, course)
        result = generate_course_documents_bundle(context, paper_dict, audit_dict, only=only_keys)
    except Exception as e:
        logger.exception(
            "Bundle generation failed for course %s: %s: %s", course_id, type(e).__name__, str(e) or repr(e)
        )
        raise HTTPException(
            status_code=500,
            detail="The document bundle could not be generated. The problem has been logged on the server; please try again or contact support.",
        )
    return {
        "status": result["status"],
        "message": "Course documents bundle generated" if result["status"] == "success" else "Course documents bundle generated with some documents missing",
        "files": {k: Path(v).name for k, v in result["files"].items()},
        "errors": result.get("errors", {}),
        "documents": result["documents"],
        "summary": result["summary"],
        "zip_filename": Path(result["zip_path"]).name,
    }


@router.get("/{course_id}/documents/download/{doc_type}")
def download_single_document(
    course_id: uuid.UUID,
    doc_type: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Downloads an individual generated document (.docx) by doc_type with pre-validation and safe headers."""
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
    qp_exam = None
    if paper:
        p_details = (paper.structure_settings or {}).get("paper_details") or {}
        qp_exam = p_details.get("exam_type") or paper.exam_type

    filename_map = {
        key: document_filename(
            safe_code,
            key,
            exam_type=qp_exam,
            version=paper.version if paper else None,
        )
        for key in ("aap", "handbook", "detailed_syllabus", "audit", "question_paper")
    }

    if doc_type not in filename_map:
        raise HTTPException(status_code=400, detail=f"Invalid document type: {doc_type}")

    # Enforce approval gate for single document export
    from app.services.document_prefill_service import prefill_document_sections
    from app.services.document_schemas import DOCUMENT_TYPES, DOCUMENT_SECTIONS_MAP

    doc_sections = (
        db.query(AAPSection)
        .filter(AAPSection.course_id == course_id, AAPSection.document_type == doc_type)
        .all()
    )
    if not doc_sections:
        doc_sections = prefill_document_sections(db, course, doc_type)

    canonical_keys = [d["key"] for d in DOCUMENT_SECTIONS_MAP.get(doc_type, [])]
    unapproved = [
        s.section_key for s in doc_sections
        if (s.section_key in canonical_keys or not canonical_keys) and (s.status != "approved" and not bool(s.approved))
    ]
    if unapproved:
        raise HTTPException(
            status_code=422,
            detail=f"Export blocked: Document '{doc_type}' contains unapproved sections: {unapproved}. All sections must be approved before export.",
        )

    filename = filename_map[doc_type]
    file_path = Path("storage") / "exports" / filename

    approved_content = {s.section_key: s.content for s in doc_sections}
    if doc_type == "handbook":
        context["handbook_sections"] = approved_content
    elif doc_type == "detailed_syllabus":
        context["detailed_syllabus_sections"] = approved_content
    elif doc_type == "aap":
        context["aap_sections"] = approved_content

    try:
        if doc_type == "aap":
            path_str = generate_aap_docx(context)
        elif doc_type == "handbook":
            path_str = generate_handbook_docx(context)
        elif doc_type == "detailed_syllabus":
            path_str = generate_detailed_syllabus_docx(context)
        elif doc_type == "audit":
            from app.services.assembly_service import is_paper_approved
            has_appr = bool(paper and is_paper_approved(paper))
            audit_dict = dict(paper.audit_data) if (has_appr and paper.audit_data) else {
                "has_approved_paper": has_appr,
                "course": {
                    "course_name": course.course_name,
                    "course_code": course.course_code or "",
                    "semester": str(course.semester) if course.semester is not None else "",
                    "department": course.department or course.program or "",
                    "faculty_name": course.faculty_name or "",
                },
                "total_marks": paper.total_marks if has_appr else "",
                "question_rows": paper.questions if has_appr else [],
                "module_weights": [],
                "bloom_weights": {},
                "course_outcomes": context.get("course_outcomes", []) if has_appr else [],
            }
            audit_dict["has_approved_paper"] = has_appr
            audit_dict["audit_sections"] = approved_content
            path_str = generate_audit_docx(audit_dict)
        elif doc_type == "question_paper":
            from app.services.assembly_service import is_paper_approved
            if not paper or not is_paper_approved(paper):
                raise HTTPException(
                    status_code=400,
                    detail="Not created: create and approve a paper in Question Paper Studio",
                )
            paper_dict = {
                "course_name": course.course_name,
                "course_code": course.course_code or "",
                "semester": str(course.semester) if course.semester is not None else "",
                "department": (course.department or course.program) if course else "",
                "questions": paper.questions if paper else [],
                "total_marks": paper.total_marks if paper else 20,
                "course_outcomes": context.get("course_outcomes", []),
                "is_approved": True,
            }
            paper_dict["question_paper_sections"] = approved_content
            path_str = generate_question_paper_docx(paper_dict)
        file_path = Path(path_str)
    except Exception as e:
        logger.exception(
            "Failed to generate %s for course %s: %s: %s", doc_type, course_id, type(e).__name__, str(e) or repr(e)
        )
        raise HTTPException(status_code=500, detail=describe_generation_error(doc_type, e)["reason"])

    # Final validation check before serving
    valid, val_err = validate_docx_file(file_path)
    if not valid:
        logger.error(f"Cannot serve corrupted file {file_path}: {val_err}")
        raise HTTPException(status_code=422, detail=f"Generated document failed validation: {val_err}")

    log_activity_event(
        db=db,
        user_id=user.id,
        event_type="download",
        course_id=course_id,
        metadata={"description": f"Downloaded {doc_type.replace('_', ' ')} for {course.course_code or 'course'}"},
    )

    return FileResponse(
        str(file_path),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=filename,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{course_id}/documents/download-all")
def download_all_documents_zip(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Downloads all generated documents in a single unified ZIP archive, built from all succeeded files."""
    from app.services.export_service import generate_course_documents_bundle
    from app.models.question_paper import QuestionPaper
    from app.services.document_prefill_service import prefill_document_sections
    from app.services.document_schemas import DOCUMENT_TYPES

    course = _assert_owns_course(db, course_id, user)

    # Enforce all-5-approved gate
    unapproved_by_doc: dict[str, list[str]] = {}
    for dt in DOCUMENT_TYPES:
        dt_sections = (
            db.query(AAPSection)
            .filter(AAPSection.course_id == course_id, AAPSection.document_type == dt)
            .all()
        )
        if not dt_sections:
            dt_sections = prefill_document_sections(db, course, dt)
        dt_unapproved = [s.section_key for s in dt_sections if s.status != "approved" and not bool(s.approved)]
        if dt_unapproved:
            unapproved_by_doc[dt] = dt_unapproved

    if unapproved_by_doc:
        raise HTTPException(
            status_code=422,
            detail=f"Export blocked: All 5 documents must be fully approved before downloading bundle. Pending unapproved sections: {unapproved_by_doc}",
        )


    safe_code = course.course_code or "course"

    try:
        context, paper_dict, audit_dict = build_bundle_inputs(db, course)
        result = generate_course_documents_bundle(context, paper_dict, audit_dict)
    except Exception as e:
        logger.exception(
            "Failed to generate ZIP bundle for course %s: %s: %s", course_id, type(e).__name__, str(e) or repr(e)
        )
        raise HTTPException(
            status_code=500,
            detail="The document bundle could not be packaged. The problem has been logged on the server; please try again.",
        )
    if not result.get("bundle_ready"):
        reasons = " ".join(result.get("errors", {}).values())
        raise HTTPException(status_code=500, detail=f"None of the 5 documents could be generated. {reasons}")

    zip_filename = f"{safe_code}_VIT_Course_Documents.zip"

    log_activity_event(
        db=db,
        user_id=user.id,
        event_type="download",
        course_id=course_id,
        metadata={"description": f"Downloaded 5-document bundle for {course.course_code or 'course'}"},
    )

    return FileResponse(
        result["zip_path"],
        media_type="application/zip",
        filename=zip_filename,
        headers={"Content-Disposition": f'attachment; filename="{zip_filename}"'},
    )