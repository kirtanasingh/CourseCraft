import uuid
from datetime import datetime
from typing import Any, Optional
from pydantic import BaseModel


class SectionResponse(BaseModel):
    course_id: uuid.UUID
    section_key: str
    content: Any
    status: str            # "generated" | "faculty_edited" | "approved" | "needs_review"
    version: int
    faculty_override: Optional[Any] = None
    needs_review: bool
    document_type: Optional[str] = "aap"
    title: Optional[str] = None
    warnings: list[str] = []
    faculty_only_warnings: list[str] = []
    updated_at: Optional[datetime] = None


class DocumentSectionItem(BaseModel):
    id: uuid.UUID
    course_id: uuid.UUID
    document_type: str
    section_key: str
    title: str
    description: Optional[str] = None
    content: Any
    status: str
    approved: bool
    approved_by: Optional[str] = None
    badge: Optional[str] = None
    version: int
    warnings: list[str] = []
    faculty_only_warnings: list[str] = []
    updated_at: Optional[datetime] = None


class DocumentSectionsResponse(BaseModel):
    course_id: uuid.UUID
    document_type: str
    document_name: str
    all_approved: bool
    approved_count: int
    total_count: int
    sections: list[DocumentSectionItem]


class DocumentApprovalStatus(BaseModel):
    document_type: str
    document_name: str
    all_approved: bool
    approved_count: int
    total_count: int
    unapproved_keys: list[str]


class AllDocumentsApprovalStatusResponse(BaseModel):
    course_id: uuid.UUID
    course_name: Optional[str] = None
    course_code: Optional[str] = None
    all_5_approved: bool
    total_approved_documents: int
    documents: dict[str, DocumentApprovalStatus]


class SectionUpdateRequest(BaseModel):
    content: Any


class SectionRegenerateRequest(BaseModel):
    instruction: Optional[str] = None


class CascadeFlagResponse(BaseModel):
    edited_section: str
    flagged_sections: list[str]


class SectionVersionResponse(BaseModel):
    version_number: int
    edit_type: str
    edited_by: Optional[uuid.UUID] = None
    created_at: datetime
    content: Any


class SectionVersionListResponse(BaseModel):
    course_id: uuid.UUID
    section_key: str
    versions: list[SectionVersionResponse]

