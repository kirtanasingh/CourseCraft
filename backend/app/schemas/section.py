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
    faculty_override: Optional[bool] = None
    needs_review: bool
    updated_at: Optional[datetime] = None


class SectionUpdateRequest(BaseModel):
    content: Any


class SectionRegenerateRequest(BaseModel):
    # Optional free-text instruction to steer the agent re-run,
    # e.g. "make CO3 more measurable, tie it to Bloom's 'analyze' level"
    instruction: Optional[str] = None


class CascadeFlagResponse(BaseModel):
    edited_section: str
    flagged_sections: list[str]


class SectionVersionResponse(BaseModel):
    version_number: int
    edit_type: str
    edited_by: Optional[uuid.UUID] = None
    created_at: datetime
    content: dict[str, Any]


class SectionVersionListResponse(BaseModel):
    course_id: uuid.UUID
    section_key: str
    versions: list[SectionVersionResponse]
