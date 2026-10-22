"""
A17 — Document assembler (python-docx)

Two jobs:
  1. Persist each of the 14 AAP sections to the `aap_sections` table so the
     Review screen (Phase 3) has something to show/edit.
  2. Hand the fully-built AAPContext to export_service.generate_aap_docx()
     (Phase 1) to produce the final DOCX.

NOTE: this calls `generate_aap_docx()` by name, matching what's described for
Phase 1's export_service.py. If your actual function signature differs,
update the call in `run()` below — the rest of this agent (section
persistence) doesn't depend on it.
"""

import uuid

from sqlalchemy.orm import Session
from sqlalchemy import select

from app.agents.base import BaseAgent
from app.models.aap_section import AAPSection
from app.services.cascade_service import ALL_SECTION_KEYS

try:
    from app.services.export_service import generate_aap_docx
except ImportError:
    generate_aap_docx = None  # Phase 1 file not present in this environment


class DocumentAssemblerAgent(BaseAgent):
    name = "A17_DocumentAssembler"

    def __init__(self, db: Session):
        self.db = db

    def run(self, context):
        course_id = uuid.UUID(context.course.course_id)

        for section_key in ALL_SECTION_KEYS:
            content = context.section_content(section_key)
            if content is None:
                continue
            self._upsert_section(course_id, section_key, content)

        self.db.commit()

        if generate_aap_docx is not None:
            docx_path = generate_aap_docx(context.model_dump())
        else:
            docx_path = None  # Phase 1 export_service not wired in this environment

        context.export_ready = docx_path is not None
        return context, docx_path

    def _upsert_section(self, course_id: uuid.UUID, section_key: str, content) -> None:
        stmt = select(AAPSection).where(
            AAPSection.course_id == course_id, AAPSection.section_key == section_key
        )
        existing = self.db.execute(stmt).scalar_one_or_none()

        if existing:
            # Only overwrite agent-generated content — never clobber a
            # faculty edit that happened mid-run (shouldn't normally occur,
            # but generation can be re-triggered while review is in progress).
            if not existing.faculty_override:
                existing.content = content
                existing.status = "generated"
                existing.version += 1
        else:
            self.db.add(
                AAPSection(
                    course_id=course_id,
                    section_key=section_key,
                    content=content,
                    faculty_override=False,
                    status="generated",
                    version=1,
                )
            )
