"""
Phase 1 Assignment Batch Service:
- Faculty RBAC & course ownership checks
- Auto-fetching canonical course, Detailed Syllabus, CO/LO/Resource counts & ISA marks
- Creating anonymous cohort batches, divisions, student slots, and initial v1 history rows
- Explicit Phase 2+ boundary stubs for design generation, DOCX rendering, ZIP/Excel, and PDF on demand
"""

from __future__ import annotations

import secrets
import uuid
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.assignment import (
    AssignmentBatch,
    AssignmentDivision,
    AssignmentItem,
    AssignmentItemVersion,
)
from app.models.course import Course
from app.models.user import User
from app.schemas.assignment import (
    AssignmentBatchCreateRequest,
    CourseAssignmentSummaryResponse,
    ModuleSummaryItem,
)
from app.services.assignment_grounding_service import extract_course_grounding
from app.services.review_workflow_service import get_user_roles

SUGGESTED_DEFAULT_MARKS = 20


def format_student_identifier(division_name: str, student_index: int) -> str:
    """Format canonical anonymous identifier: '<Division> – Student <k>'."""
    clean_div = " ".join(division_name.strip().split())
    return f"{clean_div} \u2013 Student {student_index}"


def require_faculty_role(db: Session, user: User) -> None:
    """Reject mentor-only or non-faculty users with HTTP 403."""
    roles = get_user_roles(db, user)
    if "faculty" not in roles:
        raise HTTPException(
            status_code=403,
            detail="Faculty role required to access Assignment Generator.",
        )


def get_owned_course_for_assignment(db: Session, course_id: uuid.UUID, user: User) -> Course:
    require_faculty_role(db, user)
    course = db.get(Course, course_id)
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")
    if course.user_id != user.id:
        raise HTTPException(status_code=403, detail="You do not own this course.")
    return course


def get_owned_batch(db: Session, batch_id: uuid.UUID, user: User) -> AssignmentBatch:
    require_faculty_role(db, user)
    batch = db.get(AssignmentBatch, batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Assignment batch not found")
    if batch.user_id != user.id:
        raise HTTPException(status_code=403, detail="You do not own this assignment batch.")
    return batch


def build_course_assignment_summary(
    db: Session,
    course: Course,
) -> CourseAssignmentSummaryResponse:
    """Gather all verified syllabus, CO/LO, resource, and structure facts for a course."""
    grounding = extract_course_grounding(db, course)

    modules_list: List[ModuleSummaryItem] = [
        ModuleSummaryItem(
            module_number=m.get("module_number"),
            title=m.get("title", ""),
            hours=m.get("hours"),
        )
        for m in grounding.modules_all
    ]
    co_codes = [c["code"] for c in grounding.course_outcomes]

    if grounding.isa_marks is not None:
        default_total_marks = grounding.isa_marks
        marks_suggested = False
        marks_source = "programme_structure_isa"
    else:
        default_total_marks = SUGGESTED_DEFAULT_MARKS
        marks_suggested = True
        marks_source = "suggested"

    code_label = grounding.course_code
    name_label = grounding.course_name
    course_heading = f"{code_label} – {name_label}".strip(" –") if (code_label or name_label) else "Course Assignment"
    suggested_title = f"{course_heading} Personalised Assignment"

    if modules_list:
        if len(modules_list) == 1:
            suggested_module_scope = f"Module {modules_list[0].module_number}: {modules_list[0].title}"
        else:
            suggested_module_scope = f"Modules 1–{len(modules_list)} ({name_label or code_label})"
    else:
        suggested_module_scope = "Full Course Scope"

    from app.core.config import settings

    return CourseAssignmentSummaryResponse(
        course_id=course.id,
        course_code=code_label,
        course_name=name_label,
        semester=grounding.semester,
        program=grounding.program,
        department=grounding.department,
        academic_year=grounding.academic_year,
        credits=grounding.credits,
        teaching_hours=grounding.teaching_hours,
        has_approved_detailed_syllabus=grounding.has_approved_detailed_syllabus,
        has_draft_detailed_syllabus=grounding.has_draft_detailed_syllabus,
        has_confirmed_structure=grounding.has_confirmed_structure,
        modules_count=len(modules_list),
        modules=modules_list,
        cos_count=len(co_codes),
        co_codes=co_codes,
        los_count=len(grounding.learning_outcomes),
        verified_resources_count=len(grounding.verified_resources),
        isa_marks=grounding.isa_marks,
        default_total_marks=default_total_marks,
        marks_suggested=marks_suggested,
        marks_source=marks_source,
        suggested_title=suggested_title,
        suggested_module_scope=suggested_module_scope,
        suggested_duration="1 week from date of issue",
        missing_notes=grounding.missing_notes,
        groq_quota={
            "model": str(getattr(settings, "GROQ_MODEL", "openai/gpt-oss-20b")),
            "rpm": int(getattr(settings, "GROQ_REQUESTS_PER_MINUTE", 20) or 20),
            "tpm": int(getattr(settings, "GROQ_TOKENS_PER_MINUTE", 7000) or 7000),
            "estimated_tokens_per_student": 1800,
            "source": ".env / app.core.config.Settings",
        },
    )


def create_assignment_batch(
    db: Session,
    user: User,
    payload: AssignmentBatchCreateRequest,
) -> Tuple[AssignmentBatch, Course]:
    """Validate ownership/inputs and create a persisted anonymous cohort batch."""
    course = get_owned_course_for_assignment(db, payload.course_id, user)
    summary = build_course_assignment_summary(db, course)

    title = (payload.title or "").strip() or summary.suggested_title
    module_scope = (payload.module_scope or "").strip() or summary.suggested_module_scope
    duration = (payload.duration or "").strip() or summary.suggested_duration
    mode = (payload.mode or "").strip() or "Individual"
    assignment_type = (payload.assignment_type or "").strip() or None
    co_target = (payload.co_target or "").strip() or None
    issue_date = (payload.issue_date or "").strip() or None
    deadline_date = (payload.deadline_date or "").strip() or None

    if payload.total_marks is not None:
        total_marks = payload.total_marks
        marks_suggested = False
        marks_source = "user_override"
    else:
        total_marks = summary.default_total_marks
        marks_suggested = summary.marks_suggested
        marks_source = summary.marks_source

    seed = payload.allocator_seed if payload.allocator_seed is not None else secrets.randbelow(2_147_483_646) + 1
    total_students = sum(d.student_count for d in payload.divisions)

    batch = AssignmentBatch(
        course_id=course.id,
        user_id=user.id,
        title=title,
        assignment_type=assignment_type,
        module_scope=module_scope,
        co_target=co_target,
        mode=mode,
        total_marks=total_marks,
        marks_suggested=marks_suggested,
        marks_source=marks_source,
        duration=duration,
        issue_date=issue_date,
        deadline_date=deadline_date,
        extra_options=payload.extra_options,
        allocator_seed=seed,
        status="created",
        total_students=total_students,
    )
    db.add(batch)
    db.flush()

    global_idx = 0
    for div_idx, div_in in enumerate(payload.divisions, start=1):
        division = AssignmentDivision(
            batch_id=batch.id,
            division_index=div_idx,
            division_name=div_in.division_name,
            student_count=div_in.student_count,
        )
        db.add(division)
        db.flush()

        for student_idx in range(1, div_in.student_count + 1):
            global_idx += 1
            ident = format_student_identifier(div_in.division_name, student_idx)
            item = AssignmentItem(
                batch_id=batch.id,
                division_id=division.id,
                global_index=global_idx,
                division_student_index=student_idx,
                student_identifier=ident,
                current_version=1,
                status="pending_design",
            )
            db.add(item)
            db.flush()

            ver = AssignmentItemVersion(
                item_id=item.id,
                version=1,
                created_by_action="batch_created",
            )
            db.add(ver)

    db.commit()
    db.refresh(batch)
    return batch, course


# ---------------------------------------------------------------------------
# Phase 2+ Service Stubs (intentionally unimplemented in Phase 1)
# ---------------------------------------------------------------------------


def run_design_step_stub(batch_id: uuid.UUID) -> None:
    raise NotImplementedError("Phase 2: LLM Assignment Design Step is not implemented yet.")


def render_batch_documents_stub(batch_id: uuid.UUID) -> None:
    raise NotImplementedError("Phase 2: Per-student scenario rendering & DOCX/ZIP builders are not implemented yet.")


def render_item_pdf_stub(item_id: uuid.UUID) -> None:
    raise NotImplementedError("Phase 2+: On-demand single-item PDF conversion is not implemented yet.")
