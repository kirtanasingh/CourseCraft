"""
Builds the export context for generate_aap_docx() from the database.
Read only: never writes to aap_sections, so approvals and faculty edits
are never reset by assembling the document.
"""
from typing import Any

from app.models.aap_section import AAPSection
from app.models.course import Course


def _effective_content(section: AAPSection) -> Any:
    # faculty_override is a boolean flag ("has this been manually edited"),
    # not a second copy of the data -- the actual content, edited or
    # original, always lives in section.content.
    return section.content


def build_context_from_db(course: Course, sections: list[AAPSection]) -> dict:
    ctx: dict[str, Any] = dict(course.context_snapshot or {})
    ctx["course"] = {
        **(ctx.get("course") or {}),
        "course_id": str(course.id),
        "course_name": course.course_name,
        "course_code": course.course_code or "course",
        "semester": course.semester or "",
        "academic_year": course.academic_year or "2026-27",
        "program": course.program or "",
        "department": course.department or "",
        "prerequisites": course.prerequisites or "",
    }

    for section in sections:
        value = _effective_content(section)
        if value is None:
            continue
        if section.section_key == "references":
            parsed = dict(ctx.get("parsed_syllabus") or {})
            parsed["references"] = value
            ctx["parsed_syllabus"] = parsed
        elif section.section_key == "nba_annexure":
            ctx["nba_compliance"] = value
        else:
            ctx[section.section_key] = value

    return ctx