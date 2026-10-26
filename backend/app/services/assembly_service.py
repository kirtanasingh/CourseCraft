"""
Builds the export context for generate_aap_docx() from the database.
Read only: never writes to aap_sections, so approvals and faculty edits
are never reset by assembling the document.
"""
import logging
from typing import Any

from app.models.aap_section import AAPSection
from app.models.course import Course

logger = logging.getLogger(__name__)

# Per-document section containers read by the individual generators.
_DOC_SECTION_CONTEXT_KEYS = {
    "handbook": "handbook_sections",
    "detailed_syllabus": "detailed_syllabus_sections",
    "audit": "audit_sections",
    "question_paper": "question_paper_sections",
}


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

    per_doc: dict[str, dict[str, Any]] = {k: {} for k in _DOC_SECTION_CONTEXT_KEYS}

    for section in sections:
        value = _effective_content(section)
        if value is None:
            continue
        doc_type = getattr(section, "document_type", None) or "aap"

        # Sections of the other documents (handbook, detailed syllabus, ...) share
        # section keys such as "textbooks" with the AAP but have a different shape.
        # They must never be merged into the flat AAP context, otherwise they
        # overwrite the AAP's own data (this crashed AAP generation with KeyError: 0).
        if doc_type != "aap":
            if doc_type in per_doc:
                per_doc[doc_type][section.section_key] = value
            continue

        if section.section_key == "references":
            parsed = dict(ctx.get("parsed_syllabus") or {})
            parsed["references"] = value
            ctx["parsed_syllabus"] = parsed
        elif section.section_key == "nba_annexure":
            ctx["nba_compliance"] = value
        else:
            ctx[section.section_key] = value

    for doc_type, ctx_key in _DOC_SECTION_CONTEXT_KEYS.items():
        if per_doc[doc_type] and doc_type in ("handbook", "detailed_syllabus"):
            ctx[ctx_key] = per_doc[doc_type]
    ctx["_document_sections"] = per_doc

    return ctx


def build_bundle_inputs(db, course: Course) -> tuple[dict, dict, dict]:
    """Single place that builds (context, paper_dict, audit_dict) for the 5-document bundle,
    from the course record and the saved (approved) sections."""
    from app.models.question_paper import QuestionPaper

    sections = db.query(AAPSection).filter(AAPSection.course_id == course.id).all()
    context = build_context_from_db(course, sections)
    doc_sections = context.get("_document_sections") or {}

    paper = (
        db.query(QuestionPaper)
        .filter(QuestionPaper.course_id == course.id)
        .order_by(QuestionPaper.updated_at.desc())
        .first()
    )
    paper_dict = {
        "course_name": course.course_name,
        "course_code": course.course_code or "course",
        "semester": course.semester or "VII",
        "department": course.department or "INFT",
        "questions": (paper.questions if paper else None) or [],
        "total_marks": paper.total_marks if paper else 20,
        "course_outcomes": context.get("course_outcomes", []),
    }
    if doc_sections.get("question_paper"):
        paper_dict["question_paper_sections"] = doc_sections["question_paper"]

    audit_dict = dict(paper.audit_data) if (paper and paper.audit_data) else {
        "course": {"course_name": course.course_name, "course_code": course.course_code},
        "total_marks": paper.total_marks if paper else 20,
        "course_outcomes": context.get("course_outcomes", []),
    }
    if doc_sections.get("audit"):
        audit_dict["audit_sections"] = doc_sections["audit"]

    return context, paper_dict, audit_dict