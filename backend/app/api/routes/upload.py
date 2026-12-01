"""
POST /upload/syllabus
POST /upload/marking-scheme
POST /upload/bundle

Saves the PDF, runs extraction (PyMuPDF + RapidOCR fallback + SHA256 caching),
validates document structure, and embeds chunks into pgvector via rag_service.
Supports concurrent processing of syllabus and marking scheme files.
"""

import asyncio
import os
import uuid
from pathlib import Path
from typing import Dict, Any

from fastapi import APIRouter, Depends, UploadFile, File, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db, SessionLocal
from app.core.dependencies import get_current_user
from app.models.user import User
from app.models.course import Course
from app.schemas.upload import UploadResponse, ExtractionStatus
from app.services.pdf_extraction_service import extract_pdf
from app.services.rag_service import embed_and_store
from app.services.document_validation_service import validate_document, DocumentValidationError
from app.services.analytics_service import log_activity_event

router = APIRouter(prefix="/upload", tags=["upload"])

UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "storage/uploads"))
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_CONTENT_TYPES = {"application/pdf"}
MAX_FILE_SIZE_MB = 25


def _get_owned_course(db: Session, course_id: uuid.UUID, user: User) -> Course:
    course = db.get(Course, course_id)
    if not course or course.user_id != user.id:
        raise HTTPException(status_code=404, detail="Course not found")
    return course


async def _save_upload(file: UploadFile, course_id: uuid.UUID, kind: str) -> str:
    if file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(status_code=415, detail="Only PDF files are accepted")

    contents = await file.read()
    if len(contents) > MAX_FILE_SIZE_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File exceeds {MAX_FILE_SIZE_MB}MB limit")

    if not contents.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="Invalid file content: uploaded file is not a valid PDF document")

    course_dir = UPLOAD_DIR / str(course_id)
    course_dir.mkdir(parents=True, exist_ok=True)
    dest = course_dir / f"{kind}.pdf"
    dest.write_bytes(contents)
    return str(dest)


def _sync_process_document(
    course_id: uuid.UUID,
    kind: str,
    file_path: str,
    user_id: uuid.UUID,
) -> Dict[str, Any]:
    """Runs CPU-bound extraction, validation, and chunk embedding in a worker thread."""
    extraction = extract_pdf(file_path, use_cache=True)

    try:
        validation = validate_document(extraction.full_text, kind)
    except DocumentValidationError as e:
        if os.path.exists(file_path):
            os.remove(file_path)
        raise e

    # Dedicated thread-local session for RAG embedding & DB update
    db = SessionLocal()
    try:
        chunks_created = embed_and_store(
            db=db,
            course_id=course_id,
            source_type=kind,
            source_path=file_path,
            full_text=extraction.full_text,
        )

        course = db.get(Course, course_id)
        if course:
            field_name = "syllabus_path" if kind == "syllabus" else "marking_scheme_path"
            setattr(course, field_name, file_path)
            db.commit()

        log_activity_event(
            db=db,
            user_id=user_id,
            event_type="file_uploaded",
            course_id=course_id,
            metadata={
                "description": f"Uploaded and processed {kind.replace('_', ' ')} ({len(extraction.pages)} pages, {chunks_created} chunks)",
                "kind": kind,
                "pages": len(extraction.pages),
                "chunks": chunks_created,
            },
        )
    finally:
        db.close()

    return {
        "course_id": course_id,
        "file_type": kind,
        "file_path": file_path,
        "pages_extracted": len(extraction.pages),
        "chunks_created": chunks_created,
        "keywords_preview": extraction.keywords[:10],
        "validation_confidence": validation.confidence,
    }


async def _handle_upload(
    course_id: uuid.UUID,
    kind: str,  # "syllabus" | "marking_scheme"
    file: UploadFile,
    db: Session,
    user: User,
) -> UploadResponse:
    await asyncio.to_thread(_get_owned_course, db, course_id, user)
    file_path = await _save_upload(file, course_id, kind)

    try:
        res = await asyncio.to_thread(_sync_process_document, course_id, kind, file_path, user.id)
        return UploadResponse(**res)
    except DocumentValidationError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.post("/syllabus", response_model=UploadResponse)
async def upload_syllabus(
    course_id: uuid.UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return await _handle_upload(course_id, "syllabus", file, db, user)


@router.post("/marking-scheme", response_model=UploadResponse)
async def upload_marking_scheme(
    course_id: uuid.UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return await _handle_upload(course_id, "marking_scheme", file, db, user)


@router.post("/bundle")
async def upload_bundle(
    course_id: uuid.UUID,
    syllabus_file: UploadFile = File(...),
    marking_scheme_file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    Concurrent upload and processing of both syllabus and marking scheme.
    Executes extraction, validation, and embedding concurrently in worker threads.
    """
    _ = _get_owned_course(db, course_id, user)

    # Save both files
    syl_path_coro = _save_upload(syllabus_file, course_id, "syllabus")
    mark_path_coro = _save_upload(marking_scheme_file, course_id, "marking_scheme")
    syl_path, mark_path = await asyncio.gather(syl_path_coro, mark_path_coro)

    # Process concurrently in parallel threads
    try:
        syl_task = asyncio.to_thread(_sync_process_document, course_id, "syllabus", syl_path, user.id)
        mark_task = asyncio.to_thread(_sync_process_document, course_id, "marking_scheme", mark_path, user.id)
        syl_res, mark_res = await asyncio.gather(syl_task, mark_task)

        return {
            "syllabus": UploadResponse(**syl_res),
            "marking_scheme": UploadResponse(**mark_res),
            "ready_for_generation": True,
        }
    except DocumentValidationError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.get("/status/{course_id}", response_model=ExtractionStatus)
def extraction_status(
    course_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    course = _get_owned_course(db, course_id, user)
    syllabus_uploaded = bool(getattr(course, "syllabus_path", None))
    marking_scheme_uploaded = bool(getattr(course, "marking_scheme_path", None))

    return ExtractionStatus(
        course_id=course_id,
        syllabus_uploaded=syllabus_uploaded,
        marking_scheme_uploaded=marking_scheme_uploaded,
        ready_for_generation=syllabus_uploaded and marking_scheme_uploaded,
    )
