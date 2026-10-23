"""
Document Generation Job Service.

Implements the asynchronous job pattern for generating course documents:
1. Long-running document generation executes in background threads rather than
   blocking a single HTTP request.
2. POST /api/generate/{course_id}/documents/job enqueues generation and returns
   a job_id immediately.
3. GET /api/generate/{course_id}/documents/job/{job_id} allows the frontend to
   poll status (queued / generating / complete / partial / failed), progress percentage,
   and live stage message.
4. Finished documents are served via dedicated, validated GET endpoints with proper headers.
"""

import json
import logging
import threading
import time
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session
from app.core.database import SessionLocal
from app.models.course import Course
from app.models.aap_section import AAPSection
from app.models.question_paper import QuestionPaper
from app.services.assembly_service import build_context_from_db
from app.services.export_service import (
    generate_aap_docx,
    generate_handbook_docx,
    generate_detailed_syllabus_docx,
    generate_audit_docx,
    generate_question_paper_docx,
    generate_course_documents_bundle,
    _safe_code,
)
from app.services.analytics_service import log_activity_event

logger = logging.getLogger(__name__)


@dataclass
class DocumentJobInfo:
    job_id: str
    course_id: str
    user_id: str
    doc_type: str  # "all" or specific doc_key
    status: str    # "queued" | "generating" | "complete" | "partial" | "failed"
    progress: int  # 0 to 100
    current_message: str
    files: Dict[str, str] = field(default_factory=dict)
    errors: Dict[str, str] = field(default_factory=dict)
    zip_filename: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# In-memory registry with lock
_JOBS: Dict[str, DocumentJobInfo] = {}
_JOBS_LOCK = threading.Lock()


def get_document_job(job_id: str) -> Optional[DocumentJobInfo]:
    with _JOBS_LOCK:
        return _JOBS.get(job_id)


def start_document_job(
    course_id: uuid.UUID,
    user_id: uuid.UUID,
    doc_type: str = "all",
) -> DocumentJobInfo:
    with _JOBS_LOCK:
        # Check if there is an active job for this course
        for existing in _JOBS.values():
            if existing.course_id == str(course_id) and existing.doc_type == doc_type and existing.status in ("queued", "generating"):
                return existing

        job_id = str(uuid.uuid4())
        job = DocumentJobInfo(
            job_id=job_id,
            course_id=str(course_id),
            user_id=str(user_id),
            doc_type=doc_type,
            status="queued",
            progress=0,
            current_message="Job queued for processing...",
        )
        _JOBS[job_id] = job

    # Launch background thread
    thread = threading.Thread(
        target=_run_generation_worker,
        args=(job_id, course_id, user_id, doc_type),
        daemon=True,
    )
    thread.start()
    return job


def _run_generation_worker(
    job_id: str,
    course_id: uuid.UUID,
    user_id: uuid.UUID,
    doc_type: str,
) -> None:
    db: Session = SessionLocal()
    try:
        with _JOBS_LOCK:
            job = _JOBS.get(job_id)
            if not job:
                return
            job.status = "generating"
            job.progress = 5
            job.current_message = "Loading course data and syllabus..."

        course = db.get(Course, course_id)
        if not course:
            with _JOBS_LOCK:
                job.status = "failed"
                job.current_message = "Course not found"
                job.completed_at = datetime.now(timezone.utc).isoformat()
            return

        sections = db.query(AAPSection).filter(AAPSection.course_id == course_id).all()
        context = build_context_from_db(course, sections)
        safe_code = _safe_code(context.get("course", {}))

        paper = (
            db.query(QuestionPaper)
            .filter(QuestionPaper.course_id == course_id)
            .order_by(QuestionPaper.updated_at.desc())
            .first()
        )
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

        if doc_type == "all":
            stages = [
                ("aap", "Generating Consolidated Academic Administration Plan (AAP)...", lambda: generate_aap_docx(context), 20),
                ("handbook", "Generating Lecturer Handbook...", lambda: generate_handbook_docx(context), 40),
                ("detailed_syllabus", "Generating Detailed Autonomous Syllabus...", lambda: generate_detailed_syllabus_docx(context), 60),
                ("audit", "Generating Question Paper Audit document...", lambda: generate_audit_docx(audit_dict), 75),
                ("question_paper", "Generating Question Paper finalized layout...", lambda: generate_question_paper_docx(paper_dict), 90),
            ]

            success_files: Dict[str, str] = {}
            errors: Dict[str, str] = {}

            for key, msg, func, pct in stages:
                with _JOBS_LOCK:
                    job.progress = pct
                    job.current_message = msg
                try:
                    p = func()
                    success_files[key] = Path(p).name
                except Exception as e:
                    logger.exception(f"Error generating {key} in job {job_id}: {e}")
                    errors[key] = str(e)

            # Build ZIP archive bundle
            with _JOBS_LOCK:
                job.progress = 95
                job.current_message = "Packaging verified documents into ZIP archive..."

            bundle_res = generate_course_documents_bundle(context, paper_dict, audit_dict)
            zip_filename = Path(bundle_res["zip_path"]).name

            with _JOBS_LOCK:
                job.progress = 100
                job.files = {k: Path(v).name for k, v in bundle_res["files"].items()}
                job.errors = bundle_res.get("errors", {})
                job.zip_filename = zip_filename
                job.status = bundle_res["status"]
                job.completed_at = datetime.now(timezone.utc).isoformat()
                if job.status == "success":
                    job.current_message = "All 5 documents successfully generated and verified."
                else:
                    job.current_message = f"Bundle ready with {len(job.files)} successful documents; {len(job.errors)} warnings reported."

            log_activity_event(
                db=db,
                user_id=user_id,
                event_type="document_generated",
                course_id=course_id,
                metadata={"description": f"Completed document suite generation for {course.course_code or 'course'}"},
            )

        else:
            # Single document generation
            with _JOBS_LOCK:
                job.progress = 50
                job.current_message = f"Generating {doc_type}..."

            out_file = None
            if doc_type == "aap":
                out_file = generate_aap_docx(context)
            elif doc_type == "handbook":
                out_file = generate_handbook_docx(context)
            elif doc_type == "detailed_syllabus":
                out_file = generate_detailed_syllabus_docx(context)
            elif doc_type == "audit":
                out_file = generate_audit_docx(audit_dict)
            elif doc_type == "question_paper":
                out_file = generate_question_paper_docx(paper_dict)
            else:
                raise ValueError(f"Unknown document type: {doc_type}")

            with _JOBS_LOCK:
                job.progress = 100
                job.status = "complete"
                job.files = {doc_type: Path(out_file).name}
                job.current_message = f"{doc_type} generated and validated successfully."
                job.completed_at = datetime.now(timezone.utc).isoformat()

    except Exception as e:
        logger.exception(f"Document generation job {job_id} encountered fatal error: {e}")
        with _JOBS_LOCK:
            job = _JOBS.get(job_id)
            if job:
                job.status = "failed"
                job.current_message = f"Generation failed: {e}"
                job.completed_at = datetime.now(timezone.utc).isoformat()
    finally:
        db.close()
