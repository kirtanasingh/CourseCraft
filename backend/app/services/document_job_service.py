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
from app.services.assembly_service import build_context_from_db, build_bundle_inputs
from app.services.export_service import (
    DOCUMENT_SPECS,
    generate_aap_docx,
    generate_handbook_docx,
    generate_detailed_syllabus_docx,
    generate_audit_docx,
    generate_question_paper_docx,
    generate_course_documents_bundle,
    describe_generation_error,
    format_file_size,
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
    status: str    # "queued" | "generating" | "complete" | "partial" | "success" | "failed"
    progress: int  # 0 to 100
    current_message: str
    course_code: Optional[str] = None
    course_name: Optional[str] = None
    files: Dict[str, str] = field(default_factory=dict)
    errors: Dict[str, str] = field(default_factory=dict)
    documents: List[Dict[str, Any]] = field(default_factory=list)
    steps: List[Dict[str, Any]] = field(default_factory=list)
    zip_filename: Optional[str] = None
    zip_size_bytes: int = 0
    zip_size_label: str = "—"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _initial_assembly_steps() -> List[Dict[str, Any]]:
    steps = [
        {
            "key": key,
            "label": f"Generating {label}",
            "sub": f"Document {number} of {len(DOCUMENT_SPECS)}",
            "status": "pending",
            "reason": "",
        }
        for key, number, _suffix, label in DOCUMENT_SPECS
    ]
    steps.append(
        {
            "key": "zip",
            "label": "Packaging course ZIP bundle",
            "sub": "Bundling all generated DOCX files for download",
            "status": "pending",
            "reason": "",
        }
    )
    return steps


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
    only: Optional[List[str]] = None,
) -> DocumentJobInfo:
    with _JOBS_LOCK:
        # Check if there is an active job for this course
        if not only:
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
            steps=_initial_assembly_steps() if doc_type == "all" else [],
        )
        _JOBS[job_id] = job

    # Launch background thread
    thread = threading.Thread(
        target=_run_generation_worker,
        args=(job_id, course_id, user_id, doc_type, only),
        daemon=True,
    )
    thread.start()
    return job


def _run_generation_worker(
    job_id: str,
    course_id: uuid.UUID,
    user_id: uuid.UUID,
    doc_type: str,
    only: Optional[List[str]] = None,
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

        with _JOBS_LOCK:
            job.course_code = course.course_code or ""
            job.course_name = course.course_name or ""

        context, paper_dict, audit_dict = build_bundle_inputs(db, course, wait_for_verification=True)

        if doc_type == "all":
            with _JOBS_LOCK:
                job.progress = 10
                job.current_message = f"Preparing bundle for {course.course_code or course.course_name}..."

            step_weights = {"aap": 22, "handbook": 38, "detailed_syllabus": 54, "audit": 70, "question_paper": 85, "zip": 96}

            def _on_progress(step_key: str, state: str, payload: Dict[str, Any]) -> None:
                with _JOBS_LOCK:
                    j = _JOBS.get(job_id)
                    if not j:
                        return
                    for st in j.steps:
                        if st["key"] == step_key:
                            st["status"] = state
                            if payload.get("reason"):
                                st["reason"] = payload["reason"]
                            elif state == "completed":
                                st["reason"] = ""
                            if payload.get("filename"):
                                st["sub"] = payload["filename"]
                    if state == "active":
                        j.current_message = f"Running {step_key.replace('_', ' ')}..."
                    elif step_key in step_weights and state in ("completed", "failed"):
                        j.progress = max(j.progress, step_weights[step_key])

            bundle_res = generate_course_documents_bundle(
                context,
                paper_dict,
                audit_dict,
                only=only,
                progress_callback=_on_progress,
            )
            zip_filename = Path(bundle_res["zip_path"]).name

            with _JOBS_LOCK:
                job.progress = 100
                job.files = {k: Path(v).name for k, v in bundle_res["files"].items()}
                job.errors = bundle_res.get("errors", {})
                job.documents = bundle_res.get("documents", [])
                job.zip_filename = zip_filename
                job.zip_size_bytes = int(bundle_res.get("zip_size_bytes") or 0)
                job.zip_size_label = str(bundle_res.get("zip_size_label") or format_file_size(job.zip_size_bytes))
                job.status = bundle_res["status"]
                job.completed_at = datetime.now(timezone.utc).isoformat()
                if job.status == "success":
                    job.current_message = "All 5 documents successfully generated and verified."
                else:
                    job.current_message = (
                        f"{len(job.files)} of 5 documents were generated; "
                        f"{len(job.errors)} could not be generated. See the summary for the reason."
                    )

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
        logger.exception(
            "Document generation job %s encountered fatal error: %s: %s", job_id, type(e).__name__, str(e) or repr(e)
        )
        with _JOBS_LOCK:
            job = _JOBS.get(job_id)
            if job:
                job.status = "failed"
                for st in job.steps:
                    if st.get("status") == "active":
                        st["status"] = "failed"
                        st["reason"] = str(e) or type(e).__name__
                job.current_message = (
                    "The documents could not be generated because of an unexpected problem. "
                    "It has been logged on the server; please try again."
                )
                job.completed_at = datetime.now(timezone.utc).isoformat()
    finally:
        db.close()
