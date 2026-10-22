import uuid
from typing import Optional
from pydantic import BaseModel


class UploadResponse(BaseModel):
    course_id: uuid.UUID
    file_type: str          # "syllabus" | "marking_scheme"
    file_path: str
    pages_extracted: int
    chunks_created: int
    keywords_preview: list[str] = []
    validation_confidence: str = "high"   # "high" | "medium" | "low" — from LLM document-type check
    message: str = "Upload processed successfully"


class ExtractionStatus(BaseModel):
    course_id: uuid.UUID
    syllabus_uploaded: bool
    marking_scheme_uploaded: bool
    ready_for_generation: bool
