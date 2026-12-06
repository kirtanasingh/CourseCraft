"""
Question Paper Background Job Service.

Manages asynchronous background material extraction and analysis jobs with:
- Persistent JSON job snapshots in runtime_data/job_state/
- Live per-page progress updates (pages_read, text_layer_pages, ocr_pages,
  unreadable_pages, chars_extracted, chunks_count, eta_seconds, partial_modules)
- Explicit Failure state with readable reason (never swallowed)
- Heartbeat / 60s stall detection -> "stalled" state offering Retry / Cancel
- Cancellation that preserves partial extracted pages & allows continuing
- Retry support for stalled/failed jobs or individual materials without re-upload
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.paths import JOB_STATE_DIR
from app.models.question_paper import QuestionPaperWorkflowDraft, ReferenceMaterial
from app.services.reference_material_service import (
    ExtractionCancelledError,
    build_partial_material_result,
    process_material_file,
)

logger = logging.getLogger(__name__)

STALL_TIMEOUT_SECONDS = 60.0
_JOB_PERSIST_INTERVAL_SECONDS = 0.8


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso(ts: Optional[str]) -> Optional[float]:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts).timestamp()
    except Exception:
        return None


def _job_state_path(job_id: str) -> Path:
    JOB_STATE_DIR.mkdir(parents=True, exist_ok=True)
    return JOB_STATE_DIR / f"qp_analyze_{job_id}.json"


def _persist_job_snapshot(job: "QuestionPaperJobInfo") -> None:
    try:
        path = _job_state_path(job.job_id)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(job.to_dict(), fh, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception as exc:
        logger.debug("Could not persist QP job state %s: %s", job.job_id, exc)


@dataclass
class FileJobProgress:
    file_id: str
    filename: str
    file_type: str
    file_size: int
    status: str  # "queued", "extracting", "ocr", "analyzing", "complete", "partial", "failed", "stalled", "cancelled"
    progress: int  # 0 to 100
    total_items: int = 0
    processed_items: int = 0
    scanned_pages: List[int] = field(default_factory=list)
    chunks_count: int = 0
    hierarchy: Dict[str, Any] = field(default_factory=dict)
    analysis_details: Dict[str, Any] = field(default_factory=dict)
    partial_modules: List[Dict[str, Any]] = field(default_factory=list)
    eta_seconds: Optional[int] = None
    stage_message: Optional[str] = None
    error_message: Optional[str] = None
    last_progress_at: str = field(default_factory=_utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class QuestionPaperJobInfo:
    job_id: str
    course_id: str
    session_id: str
    user_id: str
    status: str  # "queued", "extracting", "ocr", "analyzing", "complete", "partial", "failed", "stalled", "cancelled"
    progress: int  # 0 to 100
    current_message: str
    files: List[Dict[str, Any]] = field(default_factory=list)
    analysis_summary: Dict[str, Any] = field(default_factory=dict)
    partial_modules: List[Dict[str, Any]] = field(default_factory=list)
    can_continue_partial: bool = False
    eta_seconds: Optional[int] = None
    stalled: bool = False
    course_name: str = ""
    file_records: List[Dict[str, Any]] = field(default_factory=list)
    error: Optional[str] = None
    last_progress_at: str = field(default_factory=_utc_now_iso)
    created_at: str = field(default_factory=_utc_now_iso)
    completed_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


_QP_JOBS: Dict[str, QuestionPaperJobInfo] = {}
_QP_CANCEL_FLAGS: Dict[str, threading.Event] = {}
_QP_JOBS_LOCK = threading.Lock()


def _merge_module_list(
    all_modules: Dict[str, Dict[str, Any]],
    modules_in: List[Dict[str, Any]],
    fname: str,
) -> None:
    for m in modules_in:
        m_num = str(m.get("module_number") or "1")
        if m_num not in all_modules:
            all_modules[m_num] = {
                "module_number": m_num,
                "title": m.get("title") or f"Module {m_num}",
                "topics": list(m.get("topics") or []),
                "detailed_topics": list(m.get("detailed_topics") or []),
                "content_types": set(m.get("content_types") or []),
                "confidence": m.get("confidence", 0.95),
                "low_confidence": bool(m.get("low_confidence", False)),
                "review_note": m.get("review_note"),
                "sources": [fname],
            }
        else:
            for top in m.get("topics") or []:
                if top not in all_modules[m_num]["topics"]:
                    all_modules[m_num]["topics"].append(top)
            for dt in m.get("detailed_topics") or []:
                dt_name = dt.get("name") if isinstance(dt, dict) else str(dt)
                if not any(
                    (x.get("name") if isinstance(x, dict) else str(x)) == dt_name
                    for x in all_modules[m_num]["detailed_topics"]
                ):
                    all_modules[m_num]["detailed_topics"].append(
                        dt if isinstance(dt, dict) else {"name": dt_name, "pages": []}
                    )
            for ct in m.get("content_types") or []:
                all_modules[m_num]["content_types"].add(ct)
            if fname not in all_modules[m_num]["sources"]:
                all_modules[m_num]["sources"].append(fname)


def _format_summary(
    all_modules: Dict[str, Dict[str, Any]],
    all_failed_pages: List[Dict[str, Any]],
    total_files: int,
    all_details: List[Dict[str, Any]],
    analyzed_files: Optional[int] = None,
) -> Dict[str, Any]:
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
    return {
        "modules": final_summary_modules,
        "total_modules": len(final_summary_modules),
        "has_low_confidence": any(m["low_confidence"] for m in final_summary_modules),
        "failed_pages": all_failed_pages,
        "total_files": total_files,
        "analyzed_files": analyzed_files if analyzed_files is not None else total_files,
        "analysis_details": all_details,
    }


def _apply_stall_check(job: QuestionPaperJobInfo, stall_seconds: float) -> None:
    if job.status not in ("queued", "extracting", "ocr", "analyzing"):
        return
    last_ts = _parse_iso(job.last_progress_at)
    if last_ts is None:
        return
    idle = time.time() - last_ts
    if idle > stall_seconds:
        job.status = "stalled"
        job.stalled = True
        msg = f"No extraction progress for {int(idle)}s - job appears stalled. You can Retry or Cancel."
        job.current_message = msg
        job.error = msg
        for f in job.files:
            if f.get("status") in ("queued", "extracting", "ocr", "analyzing"):
                f["status"] = "stalled"
                f["error_message"] = msg
                f["stage_message"] = msg
        _persist_job_snapshot(job)


def get_question_paper_job(
    job_id: str,
    *,
    stall_seconds: float = STALL_TIMEOUT_SECONDS,
) -> Optional[QuestionPaperJobInfo]:
    with _QP_JOBS_LOCK:
        job = _QP_JOBS.get(job_id)
        if job is None:
            path = _job_state_path(job_id)
            if path.exists():
                try:
                    raw = json.loads(path.read_text(encoding="utf-8"))
                    job = QuestionPaperJobInfo(**raw)
                    # Disk-loaded active jobs without a live thread in this worker process are immediately detectable
                    if job.status in ("queued", "extracting", "ocr", "analyzing") and job_id not in _QP_CANCEL_FLAGS:
                        last_ts = _parse_iso(job.last_progress_at) or 0.0
                        if time.time() - last_ts > stall_seconds:
                            _apply_stall_check(job, stall_seconds)
                    _QP_JOBS[job_id] = job
                except Exception as exc:
                    logger.warning("Failed to load persisted job %s: %s", job_id, exc)
                    return None
        if job is not None:
            _apply_stall_check(job, stall_seconds)
        return job


def start_material_analysis_job(
    course_id: uuid.UUID,
    user_id: uuid.UUID,
    session_id: str,
    file_records: List[Dict[str, Any]],
    course_name: str = "",
    *,
    job_id: Optional[str] = None,
    force_refresh: bool = False,
) -> QuestionPaperJobInfo:
    """Enqueues an asynchronous background job to extract and analyze uploaded materials."""
    resolved_job_id = job_id or str(uuid.uuid4())
    now_iso = _utc_now_iso()

    initial_files = [
        FileJobProgress(
            file_id=str(r["material_id"]),
            filename=r["filename"],
            file_type=r.get("file_type", "textbook"),
            file_size=r.get("file_size", 0),
            status="queued",
            progress=0,
            last_progress_at=now_iso,
        ).to_dict()
        for r in file_records
    ]

    serializable_records = [
        {
            "material_id": str(r["material_id"]),
            "filename": r["filename"],
            "file_path": str(r["file_path"]),
            "file_type": r.get("file_type", "textbook"),
            "file_size": r.get("file_size", 0),
        }
        for r in file_records
    ]

    job = QuestionPaperJobInfo(
        job_id=resolved_job_id,
        course_id=str(course_id),
        session_id=session_id,
        user_id=str(user_id),
        status="queued",
        progress=0,
        current_message=f"Queued {len(file_records)} file(s) for analysis...",
        files=initial_files,
        course_name=course_name,
        file_records=serializable_records,
        last_progress_at=now_iso,
    )

    cancel_evt = threading.Event()
    with _QP_JOBS_LOCK:
        _QP_JOBS[resolved_job_id] = job
        _QP_CANCEL_FLAGS[resolved_job_id] = cancel_evt
        _persist_job_snapshot(job)

    thread = threading.Thread(
        target=_run_material_analysis_worker,
        args=(resolved_job_id, course_id, user_id, session_id, serializable_records, course_name, force_refresh),
        daemon=True,
    )
    thread.start()
    return job


def cancel_material_analysis_job(job_id: str, db: Session) -> Optional[QuestionPaperJobInfo]:
    """Signals cancellation to an active extraction job and preserves any partial pages read."""
    with _QP_JOBS_LOCK:
        job = _QP_JOBS.get(job_id)
        if not job:
            return None
        evt = _QP_CANCEL_FLAGS.get(job_id)
        if evt:
            evt.set()
        if job.status in ("queued", "extracting", "ocr", "analyzing", "stalled"):
            job.status = "cancelled"
            job.stalled = False
            job.completed_at = _utc_now_iso()
            job.current_message = (
                "Extraction cancelled. You can Retry or continue with partial text read so far."
                if job.can_continue_partial
                else "Extraction cancelled by user."
            )
            for f in job.files:
                if f.get("status") in ("queued", "extracting", "ocr", "analyzing", "stalled"):
                    f["status"] = "cancelled"
                    f["stage_message"] = "Cancelled by user"
            _persist_job_snapshot(job)
            # Reflect cancellation on queued/extracting DB rows if stalled worker isn't running
            for r in job.file_records:
                try:
                    mat = db.get(ReferenceMaterial, uuid.UUID(str(r["material_id"])))
                    if mat and mat.status in ("queued", "extracting", "ocr", "analyzing", "stalled"):
                        mat.status = "cancelled"
                        mat.error_message = "Cancelled by user"
                except Exception:
                    pass
            try:
                db.commit()
            except Exception:
                db.rollback()
        return job


def retry_material_analysis_job(
    job_id: str,
    db: Session,
    *,
    force_refresh: bool = False,
) -> QuestionPaperJobInfo:
    """Retries a failed, stalled, or cancelled analysis job using its stored file records."""
    old_job = get_question_paper_job(job_id)
    if not old_job:
        raise ValueError("Analysis job not found")

    file_records: List[Dict[str, Any]] = []
    for rec in old_job.file_records or []:
        mat_id = uuid.UUID(str(rec["material_id"]))
        mat = db.get(ReferenceMaterial, mat_id)
        if mat:
            mat.status = "queued"
            mat.error_message = None
            file_records.append({
                "material_id": mat.id,
                "filename": mat.filename,
                "file_path": mat.file_path,
                "file_type": mat.file_type,
                "file_size": rec.get("file_size", 0),
            })
        elif rec.get("file_path"):
            file_records.append(rec)

    db.commit()
    if not file_records:
        raise ValueError("No files available to retry for this job")

    return start_material_analysis_job(
        course_id=uuid.UUID(old_job.course_id),
        user_id=uuid.UUID(old_job.user_id),
        session_id=old_job.session_id,
        file_records=file_records,
        course_name=old_job.course_name,
        force_refresh=force_refresh,
    )


def retry_single_material_job(
    material: ReferenceMaterial,
    user_id: uuid.UUID,
    course_name: str,
    db: Session,
    *,
    force_refresh: bool = False,
) -> QuestionPaperJobInfo:
    """Starts a background retry job for a single ReferenceMaterial row."""
    file_path = Path(material.file_path)
    file_size = file_path.stat().st_size if file_path.exists() else 0
    material.status = "queued"
    material.error_message = None
    db.commit()

    return start_material_analysis_job(
        course_id=material.course_id,
        user_id=user_id,
        session_id=material.session_id or str(uuid.uuid4()),
        file_records=[
            {
                "material_id": material.id,
                "filename": material.filename,
                "file_path": str(file_path),
                "file_type": material.file_type or "textbook",
                "file_size": file_size,
            }
        ],
        course_name=course_name,
        force_refresh=force_refresh,
    )


def _save_workflow_draft(
    db: Session,
    user_id: uuid.UUID,
    course_id: uuid.UUID,
    session_id: str,
    file_records: List[Dict[str, Any]],
    summary: Dict[str, Any],
) -> None:
    draft = (
        db.query(QuestionPaperWorkflowDraft)
        .filter(
            QuestionPaperWorkflowDraft.course_id == course_id,
            QuestionPaperWorkflowDraft.user_id == user_id,
        )
        .first()
    )
    uploaded_payload = [
        {
            "id": str(r["material_id"]),
            "filename": r["filename"],
            "file_type": r.get("file_type", "textbook"),
            "file_size": r.get("file_size", 0),
        }
        for r in file_records
    ]
    if not draft:
        draft = QuestionPaperWorkflowDraft(
            user_id=user_id,
            course_id=course_id,
            session_id=session_id,
            current_stage="upload",
            uploaded_files=uploaded_payload,
            analysis_summary=summary,
        )
        db.add(draft)
    else:
        draft.session_id = session_id
        draft.uploaded_files = uploaded_payload
        draft.analysis_summary = summary
    db.commit()


def _run_material_analysis_worker(
    job_id: str,
    course_id: uuid.UUID,
    user_id: uuid.UUID,
    session_id: str,
    file_records: List[Dict[str, Any]],
    course_name: str,
    force_refresh: bool = False,
) -> None:
    db: Session = SessionLocal()
    last_persist_t = 0.0
    try:
        cancel_evt = _QP_CANCEL_FLAGS.get(job_id) or threading.Event()
        with _QP_JOBS_LOCK:
            job = _QP_JOBS.get(job_id)
            if not job:
                return
            job.status = "extracting"
            job.progress = 2
            job.last_progress_at = _utc_now_iso()
            job.current_message = "Starting file extraction..."
            _persist_job_snapshot(job)

        total_files = len(file_records)
        all_modules: Dict[str, Dict[str, Any]] = {}
        all_failed_pages: List[Dict[str, Any]] = []
        any_partial = False
        any_failed = False
        any_cancelled = False

        for idx, rec in enumerate(file_records):
            if cancel_evt.is_set():
                any_cancelled = True
                break

            mat_id = uuid.UUID(str(rec["material_id"]))
            file_path = Path(rec["file_path"])
            fname = rec["filename"]
            ftype = rec.get("file_type", "textbook")
            now_iso = _utc_now_iso()

            with _QP_JOBS_LOCK:
                if job_id in _QP_JOBS:
                    for f in _QP_JOBS[job_id].files:
                        if f["file_id"] == str(mat_id):
                            f["status"] = "extracting"
                            f["progress"] = 5
                            f["stage_message"] = "Opening file and scanning pages..."
                            f["last_progress_at"] = now_iso
                    _QP_JOBS[job_id].status = "extracting"
                    _QP_JOBS[job_id].last_progress_at = now_iso
                    _QP_JOBS[job_id].current_message = f"Extracting {fname} ({idx + 1}/{total_files})..."
                    _persist_job_snapshot(_QP_JOBS[job_id])

            material = db.get(ReferenceMaterial, mat_id)
            if not material:
                continue

            material.status = "extracting"
            material.error_message = None
            db.commit()

            def _event_cb(evt: Dict[str, Any], *, _idx=idx, _fname=fname, _mat_id=str(mat_id)):
                nonlocal last_persist_t
                ev_now_iso = _utc_now_iso()
                stage = str(evt.get("stage") or "extracting")
                file_pct = int(evt.get("percent") or 10)
                overall_pct = min(96, max(2, int(((_idx + (file_pct / 100.0)) / max(1, total_files)) * 95)))
                msg = str(evt.get("message") or f"{_fname}: processing...")
                eta_s = evt.get("eta_seconds")
                pages_read = int(evt.get("pages_read") or 0)
                total_pages = int(evt.get("total_pages") or 0)
                chars = int(evt.get("chars_extracted") or 0)

                with _QP_JOBS_LOCK:
                    j = _QP_JOBS.get(job_id)
                    if not j or j.status == "cancelled":
                        return
                    j.status = stage if stage in ("extracting", "ocr", "analyzing") else "extracting"
                    j.progress = overall_pct
                    j.eta_seconds = eta_s
                    j.last_progress_at = ev_now_iso
                    j.current_message = msg
                    if evt.get("partial_modules"):
                        j.partial_modules = list(evt["partial_modules"])
                    if chars >= 30 and pages_read > 0:
                        j.can_continue_partial = True

                    for f in j.files:
                        if f["file_id"] == _mat_id:
                            f["status"] = stage if stage in ("extracting", "ocr", "analyzing") else "extracting"
                            f["progress"] = file_pct
                            f["total_items"] = total_pages
                            f["processed_items"] = pages_read
                            f["eta_seconds"] = eta_s
                            f["stage_message"] = msg
                            f["last_progress_at"] = ev_now_iso
                            if evt.get("partial_modules"):
                                f["partial_modules"] = list(evt["partial_modules"])
                            f["analysis_details"] = {
                                **(f.get("analysis_details") or {}),
                                "pages_read": pages_read,
                                "text_layer_pages": int(evt.get("text_layer_pages") or 0),
                                "ocr_pages": int(evt.get("ocr_pages") or 0),
                                "unreadable_pages": int(evt.get("unreadable_pages") or 0),
                                "chars_extracted": chars,
                                "chunks_count": int(evt.get("chunks_count") or (f.get("analysis_details") or {}).get("chunks_count") or 0),
                                "detected_modules": evt.get("partial_modules") or (f.get("analysis_details") or {}).get("detected_modules") or [],
                            }

                    now_t = time.time()
                    if (now_t - last_persist_t) >= _JOB_PERSIST_INTERVAL_SECONDS:
                        _persist_job_snapshot(j)
                        last_persist_t = now_t

            def _progress_cb(cur: int, total: int, mode_or_msg: str, *, _fname=fname):
                if "Analysis" in mode_or_msg and total > 0:
                    _event_cb({
                        "stage": "analyzing",
                        "message": f"{_fname}: {mode_or_msg}",
                        "percent": min(95, int(70 + (cur / total) * 25)),
                        "pages_read": cur,
                        "total_pages": total,
                    })

            try:
                res = process_material_file(
                    file_path=file_path,
                    file_type=ftype,
                    session_id=session_id,
                    course_id=str(course_id),
                    course_name=course_name,
                    on_progress=_progress_cb,
                    on_event=_event_cb,
                    cancel_check=cancel_evt.is_set,
                    allow_cache=not force_refresh,
                    force_refresh=force_refresh,
                )

                chunks = res["chunks"]
                hierarchy = res["hierarchy"]
                scanned_pages = res["scanned_pages"]
                analysis_details = res.get("analysis_details", {})
                status = "complete" if res["status"] in ("complete", "ready") else res["status"]
                if status == "error":
                    status = "failed"

                if scanned_pages or res.get("is_partial"):
                    any_partial = True
                    msg_p = (
                        analysis_details.get("timeout_message")
                        or f"Pages {', '.join(map(str, scanned_pages))} are scanned images without extractable text."
                    )
                    all_failed_pages.append({
                        "filename": fname,
                        "scanned_pages": scanned_pages,
                        "message": msg_p,
                    })

                material.chunks = chunks
                material.extracted_text = res["extracted_text"]
                material.scanned_pages = scanned_pages
                material.analysis_metadata = {
                    "hierarchy": hierarchy,
                    "analysis_details": analysis_details,
                }
                material.status = status
                material.error_message = (
                    analysis_details.get("timeout_message")
                    if status == "partial" and analysis_details.get("timeout_message")
                    else (None if status != "failed" else "Extraction produced no readable content")
                )
                db.commit()

                _merge_module_list(all_modules, hierarchy.get("modules", []), fname)

                done_iso = _utc_now_iso()
                with _QP_JOBS_LOCK:
                    j = _QP_JOBS.get(job_id)
                    if j:
                        for f in j.files:
                            if f["file_id"] == str(mat_id):
                                f["status"] = "complete" if status in ("complete", "ready") else status
                                f["progress"] = 100
                                f["total_items"] = res["total_items"]
                                f["processed_items"] = analysis_details.get("pages_read", res["total_items"])
                                f["scanned_pages"] = scanned_pages
                                f["chunks_count"] = len(chunks)
                                f["hierarchy"] = hierarchy
                                f["analysis_details"] = analysis_details
                                f["partial_modules"] = hierarchy.get("modules") or []
                                f["eta_seconds"] = 0
                                f["stage_message"] = (
                                    f"Loaded from cache ({res['total_items']} pages)"
                                    if res.get("from_cache")
                                    else f"Completed ({analysis_details.get('pages_read', res['total_items'])} pages, {len(chunks)} chunks)"
                                )
                                f["last_progress_at"] = done_iso
                        if chunks:
                            j.can_continue_partial = True
                        j.last_progress_at = done_iso
                        j.progress = int(5 + ((idx + 1) / total_files) * 90)
                        _persist_job_snapshot(j)

            except ExtractionCancelledError as ce:
                any_cancelled = True
                logger.info("Material extraction cancelled for %s: %s", fname, ce)
                partial_res = (
                    build_partial_material_result(
                        ce.partial_result,
                        ftype,
                        fname,
                        session_id=session_id,
                        course_id=str(course_id),
                        course_name=course_name,
                    )
                    if ce.partial_result
                    else None
                )
                if partial_res and partial_res.get("chunks"):
                    any_partial = True
                    material.chunks = partial_res["chunks"]
                    material.extracted_text = partial_res["extracted_text"]
                    material.scanned_pages = partial_res["scanned_pages"]
                    material.analysis_metadata = {
                        "hierarchy": partial_res["hierarchy"],
                        "analysis_details": partial_res["analysis_details"],
                    }
                    material.status = "partial"
                    material.error_message = "Cancelled mid-extraction; partial pages preserved."
                    db.commit()
                    _merge_module_list(all_modules, partial_res["hierarchy"].get("modules", []), fname)

                    with _QP_JOBS_LOCK:
                        j = _QP_JOBS.get(job_id)
                        if j:
                            j.can_continue_partial = True
                            for f in j.files:
                                if f["file_id"] == str(mat_id):
                                    f["status"] = "partial"
                                    f["scanned_pages"] = partial_res["scanned_pages"]
                                    f["chunks_count"] = len(partial_res["chunks"])
                                    f["hierarchy"] = partial_res["hierarchy"]
                                    f["analysis_details"] = partial_res["analysis_details"]
                                    f["partial_modules"] = partial_res["hierarchy"].get("modules") or []
                                    f["stage_message"] = (
                                        f"Cancelled with {partial_res['analysis_details']['pages_read']} readable pages preserved"
                                    )
                else:
                    material.status = "cancelled"
                    material.error_message = "Cancelled by user before any readable pages were extracted."
                    db.commit()
                break

            except Exception as e:
                logger.exception("Error analyzing material %s: %s", fname, e)
                any_failed = True
                err_text = str(e) or f"{type(e).__name__}"
                material.status = "failed"
                material.error_message = err_text
                db.commit()

                fail_iso = _utc_now_iso()
                with _QP_JOBS_LOCK:
                    j = _QP_JOBS.get(job_id)
                    if j:
                        for f in j.files:
                            if f["file_id"] == str(mat_id):
                                f["status"] = "failed"
                                f["progress"] = 100
                                f["eta_seconds"] = 0
                                f["error_message"] = err_text
                                f["stage_message"] = f"Failed: {err_text}"
                                f["last_progress_at"] = fail_iso
                        j.last_progress_at = fail_iso
                        j.error = err_text
                        _persist_job_snapshot(j)

        # Build aggregated summary
        with _QP_JOBS_LOCK:
            j = _QP_JOBS.get(job_id)
            all_details = [f.get("analysis_details") for f in (j.files if j else []) if f.get("analysis_details")]

        summary = _format_summary(
            all_modules,
            all_failed_pages,
            total_files,
            all_details,
            analyzed_files=sum(1 for d in all_details if (d or {}).get("chunks_count", 0) > 0),
        )

        if all_modules:
            t_save_start = time.time()
            _save_workflow_draft(db, user_id, course_id, session_id, file_records, summary)
            saving_seconds = round(time.time() - t_save_start, 3)
            summary["saving_seconds"] = saving_seconds
            for d in all_details:
                if isinstance(d, dict) and "timing_breakdown" in d:
                    d["timing_breakdown"]["saving_seconds"] = saving_seconds

        with _QP_JOBS_LOCK:
            j = _QP_JOBS.get(job_id)
            if j:
                if any_cancelled:
                    j.status = "partial" if all_modules and any_partial else "cancelled"
                    j.current_message = (
                        "Cancelled with partial pages ready to continue."
                        if all_modules
                        else "Extraction cancelled by user."
                    )
                elif any_failed and not all_modules:
                    j.status = "failed"
                    j.current_message = j.error or "Extraction failed: could not extract readable modules."
                elif any_failed or any_partial:
                    j.status = "partial"
                    j.current_message = (
                        "Extraction completed with partial/unreadable page warnings."
                        if any_partial
                        else "Some files failed extraction; remaining files succeeded."
                    )
                else:
                    j.status = "complete"
                    j.current_message = "All reference materials analyzed successfully."

                j.progress = 100 if j.status in ("complete", "partial", "failed") else j.progress
                j.eta_seconds = 0
                j.analysis_summary = summary
                j.completed_at = _utc_now_iso()
                j.last_progress_at = _utc_now_iso()
                _persist_job_snapshot(j)

    except Exception as e:
        logger.exception("Fatal background analysis worker error for job %s: %s", job_id, e)
        with _QP_JOBS_LOCK:
            j = _QP_JOBS.get(job_id)
            if j:
                j.status = "failed"
                j.progress = 100
                j.eta_seconds = 0
                j.error = str(e)
                j.current_message = f"Extraction failed: {e}"
                j.completed_at = _utc_now_iso()
                _persist_job_snapshot(j)
    finally:
        with _QP_JOBS_LOCK:
            _QP_CANCEL_FLAGS.pop(job_id, None)
        db.close()
