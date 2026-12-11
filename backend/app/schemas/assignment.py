from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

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

    # Phase 4c structured configuration (optional; merges cleanly with extra_options)
    selected_modules: Optional[List[int]] = None
    selected_topics: Optional[List[str]] = None
    question_count: Optional[int] = Field(default=None, ge=1, le=15)
    style_mix: Optional[Dict[str, int]] = None
    style_mix_auto: Optional[bool] = None
    question_marks: Optional[List[int]] = None
    group_mode: bool = False
    group_size: Optional[int] = Field(default=None, ge=2, le=10)
    type_options: Optional[Dict[str, Any]] = None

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
        if self.style_mix and not self.style_mix_auto:
            from app.services.assignment_type_registry import (
                resolve_assignment_type_spec,
                validate_question_plan,
            )

            spec = resolve_assignment_type_spec(
                self.assignment_type,
                (self.type_options or {}).get("other_description"),
            )
            eff_count = self.question_count if self.question_count is not None else sum(int(v or 0) for v in self.style_mix.values())
            eff_total = int(self.total_marks or max(eff_count, 15))
            ok, errs, _ = validate_question_plan(
                type_id=spec["id"],
                question_count=eff_count,
                style_counts=self.style_mix,
                total_marks=eff_total,
                question_marks=self.question_marks,
            )
            if not ok:
                raise ValueError("; ".join(errs))
        return self


class ModuleSummaryItem(BaseModel):
    module_number: Optional[int] = None
    title: str
    hours: Optional[float] = None
    topics: List[str] = Field(default_factory=list)
    co_mapping: List[str] = Field(default_factory=list)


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
    groq_quota: Optional[Dict[str, Any]] = None
    assignment_types: List[Dict[str, Any]] = Field(default_factory=list)
    question_styles: List[Dict[str, Any]] = Field(default_factory=list)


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
    error: Optional[str] = None
    has_content: bool = False
    scenario_text: Optional[str] = None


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
    design_version: int = 0
    total_students: int
    divisions: List[AssignmentDivisionResponse] = Field(default_factory=list)
    error_code: Optional[str] = None
    user_message: Optional[str] = None
    created_at: Optional[datetime] = None


class AssignmentBatchDetailResponse(AssignmentBatchListItemResponse):
    items: List[AssignmentItemResponse] = Field(default_factory=list)
    allocator_stats: Optional[Dict[str, Any]] = None
    design_json: Optional[Dict[str, Any]] = None
    validation_report: Optional[Dict[str, Any]] = None
    content_validation_report: Optional[Dict[str, Any]] = None
    content_progress: Optional[Dict[str, Any]] = None
    export_validation_report: Optional[Dict[str, Any]] = None
    export_metadata: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    technical_detail: Optional[str] = None


class DesignStepRequest(BaseModel):
    regenerate: bool = False
    confirm_invalidate: bool = False
    sync: bool = False


class AllocateBatchRequest(BaseModel):
    sync: bool = False


class GenerateContentRequest(BaseModel):
    sync: bool = False
    include_design_and_allocate: bool = False


class RegenerateItemRequest(BaseModel):
    mode: Literal["variation_only", "content_only", "variation_and_content"] = "variation_only"


class RetryBatchRequest(BaseModel):
    sync: bool = False
    continue_pipeline: bool = False
    new_seed: Optional[int] = Field(default=None, ge=1, le=2_147_483_647)


class AssignmentJobStatusResponse(BaseModel):
    job_id: str
    batch_id: uuid.UUID
    mode: str
    status: str
    step: str
    progress: int
    current_message: str
    batch_status: str
    counters: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    error_code: Optional[str] = None
    user_message: Optional[str] = None
    technical_detail: Optional[str] = None


class BankDimensionHeader(BaseModel):
    name: str
    kind: str
    values_count: int


class BankRowResponse(BaseModel):
    item_id: uuid.UUID
    global_index: int
    division_id: uuid.UUID
    division_name: str
    division_student_index: int
    student_identifier: str
    current_version: int
    status: str
    error: Optional[str] = None
    has_content: bool = False
    total_estimated_hours: Optional[float] = None
    scenario_preview: Optional[str] = None
    difficulty_tier: Optional[float] = None
    tuple_values: Dict[str, str] = Field(default_factory=dict)


class PersonalisationBankResponse(BaseModel):
    batch_id: uuid.UUID
    batch_status: str
    status_label: str
    total_students: int
    filtered_total: int
    page: int
    page_size: int
    total_pages: int
    divisions: List[AssignmentDivisionResponse] = Field(default_factory=list)
    dimensions: List[BankDimensionHeader] = Field(default_factory=list)
    capacity: int = 0
    extensions_applied: List[str] = Field(default_factory=list)
    validation_report: Optional[Dict[str, Any]] = None
    content_validation_report: Optional[Dict[str, Any]] = None
    content_progress: Optional[Dict[str, Any]] = None
    rows: List[BankRowResponse] = Field(default_factory=list)


class SingleStudentRegenerateResponse(BaseModel):
    batch_id: uuid.UUID
    batch_status: str
    item: AssignmentItemResponse
    validation_report: Optional[Dict[str, Any]] = None
    content_validation_report: Optional[Dict[str, Any]] = None


class ItemVersionDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version: int
    created_by_action: str
    created_at: Optional[datetime] = None
    tuple_json: Optional[Dict[str, str]] = None
    difficulty_tier: Optional[float] = None
    scenario_text: Optional[str] = None
    content: Optional[Dict[str, Any]] = None


class AssignmentItemPreviewResponse(BaseModel):
    item_id: uuid.UUID
    batch_id: uuid.UUID
    division_name: str
    student_identifier: str
    current_version: int
    selected_version: int
    status: str
    error: Optional[str] = None
    tuple_json: Optional[Dict[str, str]] = None
    difficulty_tier: Optional[float] = None
    content: Optional[Dict[str, Any]] = None
    versions: List[ItemVersionDetailResponse] = Field(default_factory=list)
