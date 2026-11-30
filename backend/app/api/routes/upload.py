"""
POST /upload/syllabus
POST /upload/marking-scheme

Saves the PDF, runs extraction (PyMuPDF + spaCy + KeyBERT + Camelot/OCR fallback),
then chunks + embeds the text into pgvector via rag_service so agents A3-A17
can retrieve context later.

NOTE: file storage below writes to local disk under UPLOAD_DIR. Swap
`_save_upload` for a Supabase Storage upload call once bucket/creds are wired
into app/core/config.py — the rest of the pipeline is storage-agnostic.
"""

import os
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, UploadFile, File, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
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


async def _handle_upload(
    course_id: uuid.UUID,
    kind: str,  # "syllabus" | "marking_scheme"
    file: UploadFile,
    db: Session,
    user: User,
) -> UploadResponse:
    course = _get_owned_course(db, course_id, user)

    file_path = await _save_upload(file, course_id, kind)

    extraction = extract_pdf(file_path)

    try:
        validation = validate_document(extraction.full_text, kind)
    except DocumentValidationError as e:
        os.remove(file_path)  # don't leave a rejected file sitting in storage
        raise HTTPException(status_code=422, detail=str(e))

    chunks_created = embed_and_store(
        db=db,
        course_id=course_id,
        source_type=kind,
        source_path=file_path,
        full_text=extraction.full_text,
    )

    # Track upload progress on the course row so /extraction-status and the
    # frontend Upload screen can reflect what's been received.
    field_name = "syllabus_path" if kind == "syllabus" else "marking_scheme_path"
    setattr(course, field_name, file_path)
    db.commit()

    log_activity_event(
        db=db,
        user_id=user.id,
        event_type="file_uploaded",
        course_id=course_id,
        metadata={
            "description": f"Uploaded and processed {kind.replace('_', ' ')} ({len(extraction.pages)} pages, {chunks_created} chunks)",
            "kind": kind,
            "pages": len(extraction.pages),
            "chunks": chunks_created,
        },
    )

    return UploadResponse(
        course_id=course_id,
        file_type=kind,
        file_path=file_path,
        pages_extracted=len(extraction.pages),
        chunks_created=chunks_created,
        keywords_preview=extraction.keywords[:10],
        validation_confidence=validation.confidence,
    )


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


@router.get("/status/{course_id}", response_model=ExtractionStatus)
async def extraction_status(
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
