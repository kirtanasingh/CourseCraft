from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_BATCH_STUDENTS = 1000


class DivisionInput(BaseModel):
    division_name: str = Field(..., min_length=1, max_length=100)
    student_count: int = Field(..., ge=1, le=MAX_BATCH_STUDENTS)

    @field_validator("division_name")
    @classmethod
    def _clean_division_name(cls, v: str) -> str:
        cleaned = " ".join(v.strip().split())
        if not cleaned:
            raise ValueError("Division name must not be empty.")
        return cleaned


class AssignmentBatchCreateRequest(BaseModel):
    course_id: uuid.UUID
    divisions: List[DivisionInput] = Field(..., min_length=1)

    title: Optional[str] = Field(default=None, max_length=300)
    assignment_type: Optional[str] = Field(default=None, max_length=120)
    module_scope: Optional[str] = Field(default=None, max_length=500)
    co_target: Optional[str] = Field(default=None, max_length=120)
    mode: Optional[str] = Field(default="Individual", max_length=64)
    total_marks: Optional[int] = Field(default=None, ge=1, le=500)
    duration: Optional[str] = Field(default=None, max_length=200)
    issue_date: Optional[str] = Field(default=None, max_length=64)
    deadline_date: Optional[str] = Field(default=None, max_length=64)
    allocator_seed: Optional[int] = Field(default=None, ge=0, le=2_147_483_647)
    extra_options: Optional[Dict[str, Any]] = None

    @model_validator(mode="after")
    def _validate_divisions(self) -> "AssignmentBatchCreateRequest":
        seen: set[str] = set()
        total = 0
        for div in self.divisions:
            key = div.division_name.lower()
            if key in seen:
                raise ValueError(f"Duplicate division name '{div.division_name}'. Division names must be unique.")
            seen.add(key)
            total += div.student_count
        if total < 1:
            raise ValueError("Total number of students across divisions must be at least 1.")
        if total > MAX_BATCH_STUDENTS:
            raise ValueError(
                f"Total student count ({total}) exceeds the maximum batch limit of {MAX_BATCH_STUDENTS}."
            )
        return self


class ModuleSummaryItem(BaseModel):
    module_number: Optional[int] = None
    title: str
    hours: Optional[float] = None


class CourseAssignmentSummaryResponse(BaseModel):
    course_id: uuid.UUID
    course_code: str
    course_name: str
    semester: str
    program: Optional[str] = None
    department: Optional[str] = None
    academic_year: Optional[str] = None
    credits: Optional[float] = None
    teaching_hours: Optional[int] = None

    has_approved_detailed_syllabus: bool
    has_draft_detailed_syllabus: bool
    has_confirmed_structure: bool

    modules_count: int
    modules: List[ModuleSummaryItem] = Field(default_factory=list)
    cos_count: int
    co_codes: List[str] = Field(default_factory=list)
    los_count: int
    verified_resources_count: int

    isa_marks: Optional[int] = None
    default_total_marks: Optional[int] = None
    marks_suggested: bool = True
    marks_source: str = "suggested"

    suggested_title: str
    suggested_module_scope: str
    suggested_duration: str = "1 week from date of issue"
    missing_notes: List[str] = Field(default_factory=list)


class AssignmentDivisionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    division_index: int
    division_name: str
    student_count: int


class AssignmentItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    division_id: uuid.UUID
    global_index: int
    division_student_index: int
    student_identifier: str
    tuple_json: Optional[Dict[str, str]] = None
    tuple_hash: Optional[str] = None
    difficulty_tier: Optional[float] = None
    current_version: int
    status: str


class AssignmentBatchListItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    course_id: uuid.UUID
    course_code: str = ""
    course_name: str = ""
    title: str
    assignment_type: Optional[str] = None
    module_scope: Optional[str] = None
    co_target: Optional[str] = None
    mode: str
    total_marks: Optional[int] = None
    marks_suggested: bool
    marks_source: Optional[str] = None
    duration: str
    issue_date: Optional[str] = None
    deadline_date: Optional[str] = None
    allocator_seed: int
    status: str
    total_students: int
    divisions: List[AssignmentDivisionResponse] = Field(default_factory=list)
    created_at: Optional[datetime] = None


class AssignmentBatchDetailResponse(AssignmentBatchListItemResponse):
    items: List[AssignmentItemResponse] = Field(default_factory=list)
    allocator_stats: Optional[Dict[str, Any]] = None
    design_json: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
