"""
Question Paper Background Job Service.

Manages asynchronous background material extraction and analysis jobs.
- Enqueues jobs, returning job_id immediately.
- Worker thread extracts pages/slides, detects scanned pages, and performs grounded hierarchy analysis.
- Reports real-time per-file status, processed counts, scanned pages, and real error messages.
"""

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
from app.models.question_paper import ReferenceMaterial, QuestionPaperWorkflowDraft
from app.services.reference_material_service import process_material_file

logger = logging.getLogger(__name__)


@dataclass
class FileJobProgress:
    file_id: str
    filename: str
    file_type: str
    file_size: int
    status: str  # "queued", "extracting", "analyzing", "complete", "partial", "error"
    progress: int  # 0 to 100
    total_items: int = 0  # pages or slides
    processed_items: int = 0
    scanned_pages: List[int] = field(default_factory=list)
    chunks_count: int = 0
    hierarchy: Dict[str, Any] = field(default_factory=dict)
    analysis_details: Dict[str, Any] = field(default_factory=dict)
    error_message: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class QuestionPaperJobInfo:
    job_id: str
    course_id: str
    session_id: str
    user_id: str
    status: str  # "queued", "analyzing", "complete", "partial", "failed"
    progress: int  # 0 to 100
    current_message: str
    files: List[Dict[str, Any]] = field(default_factory=list)
    analysis_summary: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


_QP_JOBS: Dict[str, QuestionPaperJobInfo] = {}
_QP_JOBS_LOCK = threading.Lock()


def get_question_paper_job(job_id: str) -> Optional[QuestionPaperJobInfo]:
    with _QP_JOBS_LOCK:
        return _QP_JOBS.get(job_id)


def start_material_analysis_job(
    course_id: uuid.UUID,
    user_id: uuid.UUID,
    session_id: str,
    file_records: List[Dict[str, Any]],  # [{"material_id": ..., "file_path": ..., "filename": ..., "file_type": ..., "file_size": ...}]
    course_name: str = "",
) -> QuestionPaperJobInfo:
    """Enqueues an asynchronous background job to extract and analyze uploaded materials."""
    job_id = str(uuid.uuid4())

    initial_files = [
        FileJobProgress(
            file_id=str(r["material_id"]),
            filename=r["filename"],
            file_type=r.get("file_type", "reference_book"),
            file_size=r.get("file_size", 0),
            status="queued",
            progress=0,
        ).to_dict()
        for r in file_records
    ]

    job = QuestionPaperJobInfo(
        job_id=job_id,
        course_id=str(course_id),
        session_id=session_id,
        user_id=str(user_id),
        status="queued",
        progress=0,
        current_message=f"Queued {len(file_records)} file(s) for analysis...",
        files=initial_files,
    )

    with _QP_JOBS_LOCK:
        _QP_JOBS[job_id] = job

    # Launch background worker thread
    thread = threading.Thread(
        target=_run_material_analysis_worker,
        args=(job_id, course_id, user_id, session_id, file_records, course_name),
        daemon=True,
    )
    thread.start()
    return job


def _run_material_analysis_worker(
    job_id: str,
    course_id: uuid.UUID,
    user_id: uuid.UUID,
    session_id: str,
    file_records: List[Dict[str, Any]],
    course_name: str,
) -> None:
    db: Session = SessionLocal()
    try:
        with _QP_JOBS_LOCK:
            job = _QP_JOBS.get(job_id)
            if not job:
                return
            job.status = "analyzing"
            job.progress = 5
            job.current_message = "Starting file extraction and content analysis..."

        total_files = len(file_records)
        all_modules: Dict[str, Dict[str, Any]] = {}
        all_failed_pages: List[Dict[str, Any]] = []
        any_partial = False
        any_failed = False

        for idx, rec in enumerate(file_records):
            mat_id = rec["material_id"]
            file_path = Path(rec["file_path"])
            fname = rec["filename"]
            ftype = rec.get("file_type", "reference_book")

            with _QP_JOBS_LOCK:
                if job_id in _QP_JOBS:
                    for f in _QP_JOBS[job_id].files:
                        if f["file_id"] == str(mat_id):
                            f["status"] = "extracting"
                            f["progress"] = 20
                    _QP_JOBS[job_id].current_message = f"Extracting {fname} ({idx + 1}/{total_files})..."

            material = db.get(ReferenceMaterial, mat_id)
            if not material:
                continue

            try:
                def progress_cb(cur: int, total: int, mode_or_msg: str):
                    with _QP_JOBS_LOCK:
                        if job_id in _QP_JOBS:
                            if "OCR" in mode_or_msg or "Analysis" in mode_or_msg:
                                _QP_JOBS[job_id].current_message = f"{fname}: {mode_or_msg}"
                                if "OCR" in mode_or_msg and total > 0:
                                    _QP_JOBS[job_id].progress = min(60, int(10 + (cur / total) * 50))
                                elif "Analysis" in mode_or_msg and total > 0:
                                    _QP_JOBS[job_id].progress = min(90, int(60 + (cur / total) * 30))
                            elif mode_or_msg == "ocr_cache":
                                _QP_JOBS[job_id].current_message = f"Loaded OCR cache page {cur}/{total} for {fname}..."
                            else:
                                _QP_JOBS[job_id].current_message = f"Reading page {cur}/{total} for {fname}..."

                # Deep extraction, scanned detection, grounded hierarchy
                res = process_material_file(
                    file_path=file_path,
                    file_type=ftype,
                    session_id=session_id,
                    course_id=str(course_id),
                    course_name=course_name,
                    on_progress=progress_cb,
                )

                chunks = res["chunks"]
                hierarchy = res["hierarchy"]
                scanned_pages = res["scanned_pages"]
                analysis_details = res.get("analysis_details", {})
                status = "complete" if res["status"] in ("complete", "ready") else res["status"]

                if scanned_pages:
                    any_partial = True
                    all_failed_pages.append({
                        "filename": fname,
                        "scanned_pages": scanned_pages,
                        "message": f"Pages {', '.join(map(str, scanned_pages))} are scanned images without extractable text.",
                    })

                material.chunks = chunks
                material.extracted_text = res["extracted_text"]
                material.scanned_pages = scanned_pages
                material.analysis_metadata = {
                    "hierarchy": hierarchy,
                    "analysis_details": analysis_details,
                }
                material.status = status
                material.error_message = None if status != "error" else "Extraction produced no readable content"
                db.commit()

                # Merge modules into aggregated hierarchy
                for m in hierarchy.get("modules", []):
                    m_num = m["module_number"]
                    if m_num not in all_modules:
                        all_modules[m_num] = {
                            "module_number": m_num,
                            "title": m["title"],
                            "topics": list(m.get("topics", [])),
                            "detailed_topics": list(m.get("detailed_topics", [])),
                            "content_types": set(m.get("content_types", [])),
                            "confidence": m.get("confidence", 0.95),
                            "low_confidence": m.get("low_confidence", False),
                            "review_note": m.get("review_note"),
                            "sources": [fname],
                        }
                    else:
                        for top in m.get("topics", []):
                            if top not in all_modules[m_num]["topics"]:
                                all_modules[m_num]["topics"].append(top)
                        for dt in m.get("detailed_topics", []):
                            dt_name = dt.get("name") if isinstance(dt, dict) else str(dt)
                            if not any((x.get("name") if isinstance(x, dict) else str(x)) == dt_name for x in all_modules[m_num]["detailed_topics"]):
                                all_modules[m_num]["detailed_topics"].append(dt if isinstance(dt, dict) else {"name": dt_name, "pages": []})
                        for ct in m.get("content_types", []):
                            all_modules[m_num]["content_types"].add(ct)
                        if fname not in all_modules[m_num]["sources"]:
                            all_modules[m_num]["sources"].append(fname)

                with _QP_JOBS_LOCK:
                    if job_id in _QP_JOBS:
                        for f in _QP_JOBS[job_id].files:
                            if f["file_id"] == str(mat_id):
                                f["status"] = "complete" if status in ("complete", "ready") else status
                                f["progress"] = 100
                                f["total_items"] = res["total_items"]
                                f["processed_items"] = res["total_items"]
                                f["scanned_pages"] = scanned_pages
                                f["chunks_count"] = len(chunks)
                                f["hierarchy"] = hierarchy
                                f["analysis_details"] = analysis_details

            except Exception as e:
                logger.exception(f"Error analyzing material {fname}: {e}")
                any_failed = True
                err_text = str(e)
                material.status = "error"
                material.error_message = err_text
                db.commit()

                with _QP_JOBS_LOCK:
                    if job_id in _QP_JOBS:
                        for f in _QP_JOBS[job_id].files:
                            if f["file_id"] == str(mat_id):
                                f["status"] = "error"
                                f["progress"] = 100
                                f["error_message"] = err_text

            # Update overall progress
            with _QP_JOBS_LOCK:
                if job_id in _QP_JOBS:
                    _QP_JOBS[job_id].progress = int(10 + ((idx + 1) / total_files) * 85)

        # Format final aggregated hierarchy
        final_summary_modules = []
        for m_key in sorted(all_modules.keys(), key=lambda x: int(x) if x.isdigit() else 99):
            mod = all_modules[m_key]
            final_summary_modules.append({
                "module_number": mod["module_number"],
                "title": mod["title"],
                "topics": mod["topics"][:8],
                "detailed_topics": mod.get("detailed_topics", [])[:8],
                "content_types": sorted(list(mod["content_types"])),
                "confidence": mod["confidence"],
                "low_confidence": mod["low_confidence"],
                "review_note": mod.get("review_note"),
                "sources": mod["sources"],
            })

        all_details = []
        with _QP_JOBS_LOCK:
            if job_id in _QP_JOBS:
                all_details = [f.get("analysis_details") for f in _QP_JOBS[job_id].files if f.get("analysis_details")]

        summary = {
            "modules": final_summary_modules,
            "total_modules": len(final_summary_modules),
            "has_low_confidence": any(m["low_confidence"] for m in final_summary_modules),
            "failed_pages": all_failed_pages,
            "total_files": total_files,
            "analyzed_files": total_files,
            "analysis_details": all_details,
        }

        t_save_start = time.time()
        # Persist or update draft state in database
        draft = (
            db.query(QuestionPaperWorkflowDraft)
            .filter(
                QuestionPaperWorkflowDraft.course_id == course_id,
                QuestionPaperWorkflowDraft.user_id == user_id,
            )
            .first()
        )
        if not draft:
            draft = QuestionPaperWorkflowDraft(
                user_id=user_id,
                course_id=course_id,
                session_id=session_id,
                current_stage="summary",
                uploaded_files=[
                    {
                        "id": str(r["material_id"]),
                        "filename": r["filename"],
                        "file_type": r.get("file_type", "reference_book"),
                        "file_size": r.get("file_size", 0),
                    }
                    for r in file_records
                ],
                analysis_summary=summary,
            )
            db.add(draft)
        else:
            draft.session_id = session_id
            draft.current_stage = "summary"
            draft.uploaded_files = [
                {
                    "id": str(r["material_id"]),
                    "filename": r["filename"],
                    "file_type": r.get("file_type", "reference_book"),
                    "file_size": r.get("file_size", 0),
                }
                for r in file_records
            ]
            draft.analysis_summary = summary

        db.commit()
        saving_seconds = round(time.time() - t_save_start, 3)
        summary["saving_seconds"] = saving_seconds
        for d in all_details:
            if isinstance(d, dict) and "timing_breakdown" in d:
                d["timing_breakdown"]["saving_seconds"] = saving_seconds

        with _QP_JOBS_LOCK:
            if job_id in _QP_JOBS:
                if any_failed and not all_modules:
                    final_status = "failed"
                    msg = "Analysis failed: could not extract readable modules from uploaded materials."
                elif any_failed or any_partial:
                    final_status = "partial"
                    msg = "Analysis completed with partial scanned warnings" if any_partial else "Some reference materials could not be fully analyzed."
                else:
                    final_status = "complete"
                    msg = "All reference materials analyzed successfully."

                _QP_JOBS[job_id].status = final_status
                _QP_JOBS[job_id].progress = 100
                _QP_JOBS[job_id].analysis_summary = summary
                _QP_JOBS[job_id].completed_at = datetime.now(timezone.utc).isoformat()
                _QP_JOBS[job_id].current_message = msg

    except Exception as e:
        logger.exception(f"Fatal background analysis worker error for job {job_id}: {e}")
        with _QP_JOBS_LOCK:
            if job_id in _QP_JOBS:
                _QP_JOBS[job_id].status = "failed"
                _QP_JOBS[job_id].progress = 100
                _QP_JOBS[job_id].error = str(e)
                _QP_JOBS[job_id].current_message = f"Analysis failed: {e}"
    finally:
        db.close()
