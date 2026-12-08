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

import hashlib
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
from app.core.paths import EXPORTS_DIR, JOB_STATE_DIR
from app.models.course import Course
from app.models.aap_section import AAPSection
from app.models.question_paper import QuestionPaper
from app.services.document_schemas import DOCUMENT_SECTIONS_MAP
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
    started_monotonic: float = field(default_factory=time.monotonic)
    completed_monotonic: Optional[float] = None
    estimated_total_seconds: float = 12.0
    already_complete: bool = False

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        now_m = self.completed_monotonic if self.completed_monotonic is not None else time.monotonic()
        elapsed = max(0.0, round(now_m - self.started_monotonic, 1))
        d["elapsed_seconds"] = elapsed
        est_total = max(self.estimated_total_seconds, elapsed if self.status in ("queued", "generating") else elapsed)
        if self.status in ("complete", "success", "partial", "failed"):
            rem = 0.0
            est_total = elapsed
        elif self.progress > 15:
            projected = elapsed * (100.0 / max(15, self.progress))
            est_total = round(max(est_total, projected), 1)
            rem = max(0.0, round(est_total - elapsed, 1))
        else:
            rem = max(0.0, round(est_total - elapsed, 1))
        d["estimated_total_seconds"] = round(est_total, 1)
        d["estimated_remaining_seconds"] = rem
        d.pop("started_monotonic", None)
        d.pop("completed_monotonic", None)
        return d


def _initial_assembly_steps() -> List[Dict[str, Any]]:
    steps = [
        {
            "key": key,
            "label": f"Generating {label}",
            "sub": f"Document {number} of {len(DOCUMENT_SPECS)}",
            "status": "pending",
            "reason": "",
            "started_at": None,
            "completed_at": None,
            "elapsed_seconds": None,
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
            "started_at": None,
            "completed_at": None,
            "elapsed_seconds": None,
        }
    )
    return steps


_DOC_LABELS = {
    "aap": "AAP",
    "handbook": "Lecturer Handbook",
    "detailed_syllabus": "Detailed Syllabus",
    "audit": "Question Paper Audit",
    "question_paper": "Question Paper",
    "mapping": "Curriculum Mapping",
}


def compute_canonical_section_counts(sections: List[AAPSection]) -> Dict[str, Any]:
    """
    Count canonical sections deduplicated per `(document_type, section_key)`
    matching `DOCUMENT_SECTIONS_MAP` exactly (ignoring legacy non-canonical rows).
    """
    canonical_map: Dict[str, set[str]] = {
        dt: {item["key"] for item in defs if isinstance(item, dict) and item.get("key")}
        for dt, defs in DOCUMENT_SECTIONS_MAP.items()
    }
    title_map: Dict[tuple[str, str], str] = {
        (dt, item["key"]): str(item.get("title") or item["key"])
        for dt, defs in DOCUMENT_SECTIONS_MAP.items()
        for item in defs
        if isinstance(item, dict) and item.get("key")
    }

    by_doc_key: Dict[tuple[str, str], AAPSection] = {}
    for s in sections:
        dt = (s.document_type or "aap").strip() or "aap"
        sk = (s.section_key or "").strip()
        if dt not in canonical_map or sk not in canonical_map[dt]:
            continue
        existing = by_doc_key.get((dt, sk))
        if existing is None:
            by_doc_key[(dt, sk)] = s
        else:
            existing_ok = existing.status == "approved" or bool(existing.approved)
            new_ok = s.status == "approved" or bool(s.approved)
            if new_ok and not existing_ok:
                by_doc_key[(dt, sk)] = s

    per_document: Dict[str, Dict[str, Any]] = {}
    missing_sections: List[Dict[str, str]] = []
    total_all = 0
    approved_all = 0

    for dt, defs in DOCUMENT_SECTIONS_MAP.items():
        keys = [item["key"] for item in defs if isinstance(item, dict) and item.get("key")]
        doc_total = len(keys)
        doc_approved = 0
        doc_missing: List[Dict[str, str]] = []
        for sk in keys:
            row = by_doc_key.get((dt, sk))
            is_ok = bool(row and (row.status == "approved" or bool(row.approved)))
            if is_ok:
                doc_approved += 1
            else:
                item = {
                    "document_type": dt,
                    "document_label": _DOC_LABELS.get(dt, dt.replace("_", " ").title()),
                    "section_key": sk,
                    "title": title_map.get((dt, sk), sk),
                }
                doc_missing.append(item)
                missing_sections.append(item)

        per_document[dt] = {
            "label": _DOC_LABELS.get(dt, dt.replace("_", " ").title()),
            "approved": doc_approved,
            "total": doc_total,
            "missing": doc_missing,
        }
        total_all += doc_total
        approved_all += doc_approved

    aap_counts = per_document.get("aap") or {"approved": 0, "total": len(DOCUMENT_SECTIONS_MAP.get("aap", []))}
    return {
        "approved_sections_count": approved_all,
        "total_sections_count": total_all,
        "aap_approved_count": aap_counts["approved"],
        "aap_total_count": aap_counts["total"],
        "per_document_counts": per_document,
        "missing_sections": missing_sections,
        "all_approved": total_all > 0 and approved_all == total_all,
    }


def compute_assembly_input_fingerprint(db: Session, course: Course) -> str:
    """Stable fingerprint of course snapshot, canonical sections, and approved question paper."""
    sections = db.query(AAPSection).filter(AAPSection.course_id == course.id).all()
    canonical_map = {
        dt: {item["key"] for item in defs if isinstance(item, dict) and item.get("key")}
        for dt, defs in DOCUMENT_SECTIONS_MAP.items()
    }
    sec_records = []
    for s in sections:
        dt = (s.document_type or "aap").strip() or "aap"
        if dt in canonical_map and s.section_key in canonical_map[dt]:
            c_json = json.dumps(s.content, sort_keys=True, default=str)
            c_hash = hashlib.sha256(c_json.encode("utf-8")).hexdigest()[:12]
            sec_records.append(f"{dt}:{s.section_key}:{s.status}:{bool(s.approved)}:{c_hash}")
    sec_records.sort()

    paper = (
        db.query(QuestionPaper)
        .filter(QuestionPaper.course_id == course.id)
        .order_by(QuestionPaper.version.desc(), QuestionPaper.updated_at.desc())
        .first()
    )
    paper_sig = ""
    if paper:
        paper_sig = f"{paper.id}:{paper.version}:{paper.status}:{paper.updated_at}"

    snap = course.context_snapshot if isinstance(course.context_snapshot, dict) else {}
    snap_sig = hashlib.sha256(json.dumps(snap, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:12]
    raw = "|".join([str(course.id), str(course.updated_at), snap_sig, paper_sig, *sec_records])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _assembly_state_path(course_id: str) -> Path:
    return JOB_STATE_DIR / f"assembly_state_{course_id}.json"


def load_assembly_state(course_id: str) -> Dict[str, Any]:
    path = _assembly_state_path(course_id)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def save_assembly_state(
    course_id: str,
    *,
    input_fingerprint: str,
    job_id: str,
    files: Dict[str, str],
    documents: List[Dict[str, Any]],
    zip_filename: str,
    zip_size_bytes: int,
    zip_size_label: str,
    status: str,
) -> None:
    try:
        JOB_STATE_DIR.mkdir(parents=True, exist_ok=True)
        payload = {
            "course_id": course_id,
            "input_fingerprint": input_fingerprint,
            "job_id": job_id,
            "status": status,
            "assembled_at": datetime.now(timezone.utc).isoformat(),
            "files": files,
            "documents": documents,
            "zip_filename": zip_filename,
            "zip_size_bytes": zip_size_bytes,
            "zip_size_label": zip_size_label,
        }
        _assembly_state_path(course_id).write_text(json.dumps(payload, indent=2), encoding="utf-8")
    except Exception as exc:
        logger.warning("Could not save assembly state for %s: %s", course_id, exc)


def get_active_job_for_course(course_id: str, doc_type: str = "all") -> Optional[DocumentJobInfo]:
    with _JOBS_LOCK:
        for job in _JOBS.values():
            if job.course_id == str(course_id) and job.doc_type == doc_type and job.status in ("queued", "generating"):
                return job
    return None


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
    force: bool = True,
) -> DocumentJobInfo:
    with _JOBS_LOCK:
        # Strict double-start guard: always reuse any active queued/generating job
        if not only:
            for existing in _JOBS.values():
                if existing.course_id == str(course_id) and existing.doc_type == doc_type and existing.status in ("queued", "generating"):
                    return existing

            # Idempotent auto-start guard: when force=False, reuse completed up-to-date assembly
            if not force and doc_type == "all":
                db_chk = SessionLocal()
                try:
                    c_obj = db_chk.get(Course, course_id)
                    if c_obj is not None:
                        fp_now = compute_assembly_input_fingerprint(db_chk, c_obj)
                        saved = load_assembly_state(str(course_id))
                        saved_files = saved.get("files") or {}
                        files_ok = bool(saved_files) and all((EXPORTS_DIR / fname).exists() for fname in saved_files.values())
                        zip_ok = bool(saved.get("zip_filename")) and (EXPORTS_DIR / saved["zip_filename"]).exists()
                        if saved.get("input_fingerprint") == fp_now and files_ok and zip_ok:
                            cached_steps = _initial_assembly_steps()
                            doc_map = {d["key"]: d for d in (saved.get("documents") or []) if isinstance(d, dict)}
                            for st in cached_steps:
                                if st["key"] == "zip":
                                    st["status"] = "completed"
                                    st["sub"] = saved.get("zip_filename") or st["sub"]
                                elif st["key"] in doc_map:
                                    d = doc_map[st["key"]]
                                    st["status"] = "completed" if d.get("status") == "generated" else "failed"
                                    st["reason"] = d.get("reason") or ""
                            return DocumentJobInfo(
                                job_id=str(saved.get("job_id") or uuid.uuid4()),
                                course_id=str(course_id),
                                user_id=str(user_id),
                                doc_type=doc_type,
                                status=str(saved.get("status") or "success"),
                                progress=100,
                                current_message="Already assembled for current approved sections.",
                                course_code=c_obj.course_code or "",
                                course_name=c_obj.course_name or "",
                                files=saved_files,
                                documents=saved.get("documents") or [],
                                steps=cached_steps,
                                zip_filename=saved.get("zip_filename"),
                                zip_size_bytes=int(saved.get("zip_size_bytes") or 0),
                                zip_size_label=str(saved.get("zip_size_label") or "—"),
                                completed_at=saved.get("assembled_at"),
                                completed_monotonic=time.monotonic(),
                                already_complete=True,
                            )
                finally:
                    db_chk.close()

        job_id = str(uuid.uuid4())
        init_steps = _initial_assembly_steps() if doc_type == "all" else []
        job = DocumentJobInfo(
            job_id=job_id,
            course_id=str(course_id),
            user_id=str(user_id),
            doc_type=doc_type,
            status="queued",
            progress=5,
            current_message="Job queued for processing...",
            steps=init_steps,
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
            job.progress = 8
            job.current_message = "Loading approved course sections from database..."

        course = db.get(Course, course_id)
        if not course:
            with _JOBS_LOCK:
                job.status = "failed"
                job.current_message = "Course not found"
                job.completed_at = datetime.now(timezone.utc).isoformat()
                job.completed_monotonic = time.monotonic()
            return

        with _JOBS_LOCK:
            job.course_code = course.course_code or ""
            job.course_name = course.course_name or ""

        input_fp = compute_assembly_input_fingerprint(db, course)
        # Assembly runs offline from DB without external network or LLM waits
        context, paper_dict, audit_dict = build_bundle_inputs(db, course, wait_for_verification=False)

        if doc_type == "all":
            with _JOBS_LOCK:
                job.progress = 15
                job.current_message = f"Generating documents in parallel for {course.course_code or course.course_name}..."

            def _on_progress(step_key: str, state: str, payload: Dict[str, Any]) -> None:
                now_iso = datetime.now(timezone.utc).isoformat()
                with _JOBS_LOCK:
                    j = _JOBS.get(job_id)
                    if not j:
                        return
                    for st in j.steps:
                        if st["key"] == step_key:
                            st["status"] = state
                            if state == "active" and not st.get("started_at"):
                                st["started_at"] = now_iso
                                st["_started_m"] = time.monotonic()
                            elif state in ("completed", "failed"):
                                st["completed_at"] = now_iso
                                if st.get("_started_m") is not None:
                                    st["elapsed_seconds"] = round(max(0.0, time.monotonic() - st["_started_m"]), 2)
                            if payload.get("reason"):
                                st["reason"] = payload["reason"]
                            elif state == "completed":
                                st["reason"] = ""
                            if payload.get("filename"):
                                st["sub"] = payload["filename"]

                    done_docs = sum(1 for st in j.steps if st["key"] != "zip" and st["status"] in ("completed", "failed"))
                    zip_done = any(st["key"] == "zip" and st["status"] in ("completed", "failed") for st in j.steps)
                    active_names = [st["key"].replace("_", " ") for st in j.steps if st["status"] == "active"]
                    if zip_done:
                        j.progress = 98
                    elif done_docs > 0:
                        j.progress = max(j.progress, 15 + int((done_docs / 5.0) * 75))
                    if state == "active":
                        if active_names:
                            j.current_message = f"Generating: {', '.join(active_names[:3])}{'...' if len(active_names) > 3 else ''}"

            bundle_res = generate_course_documents_bundle(
                context,
                paper_dict,
                audit_dict,
                only=only,
                progress_callback=_on_progress,
            )
            zip_filename = Path(bundle_res["zip_path"]).name

            with _JOBS_LOCK:
                for st in job.steps:
                    st.pop("_started_m", None)
                job.progress = 100
                job.files = {k: Path(v).name for k, v in bundle_res["files"].items()}
                job.errors = bundle_res.get("errors", {})
                job.documents = bundle_res.get("documents", [])
                job.zip_filename = zip_filename
                job.zip_size_bytes = int(bundle_res.get("zip_size_bytes") or 0)
                job.zip_size_label = str(bundle_res.get("zip_size_label") or format_file_size(job.zip_size_bytes))
                job.status = bundle_res["status"]
                job.completed_at = datetime.now(timezone.utc).isoformat()
                job.completed_monotonic = time.monotonic()
                if job.status == "success":
                    job.current_message = "All 5 documents successfully generated and verified."
                else:
                    job.current_message = (
                        f"{len(job.files)} of 5 documents were generated; "
                        f"{len(job.errors)} could not be generated. See the summary for the reason."
                    )

            save_assembly_state(
                str(course_id),
                input_fingerprint=input_fp,
                job_id=job_id,
                files=job.files,
                documents=job.documents,
                zip_filename=zip_filename,
                zip_size_bytes=job.zip_size_bytes,
                zip_size_label=job.zip_size_label,
                status=job.status,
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
