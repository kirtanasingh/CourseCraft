"""
Versioned storage model for Detailed Syllabus Studio (mirrors QuestionPaper model pattern).

Approve freezes the version (`status == "Approved"`). Editing an approved record
creates a new draft version (`version + 1`) linked via `parent_version_id`.
"""

import uuid

from sqlalchemy import Column, DateTime, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.core.database import Base


class DetailedSyllabus(Base):
    __tablename__ = "detailed_syllabi"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    course_id = Column(UUID(as_uuid=True), ForeignKey("courses.id"), nullable=True)
    parent_version_id = Column(UUID(as_uuid=True), nullable=True)

    title = Column(String, nullable=False)
    course_code = Column(String, nullable=True)
    version = Column(Integer, default=1, nullable=False)
    status = Column(String, default="Draft", nullable=False)  # Draft | Approved
    source_type = Column(String, default="generated", nullable=False)  # generated | imported

    # Full structured JSON:
    # {
    #   "header": {...},
    #   "confirmed_structure_facts": {...},
    #   "modules": [...],
    #   "preamble": str,
    #   "objectives": [str, ...],
    #   "course_outcomes": [...],
    #   "module_co_map": {...},
    #   "learning_outcomes": [...],
    #   "matrices": {"co_lo_pi": ..., "co_po": ..., "co_pso": ..., "denominator": N, ...},
    #   "assessment_criteria": [...],
    #   "textbooks": [...],
    #   "reference_books": [...],
    #   "online_references": [...],
    #   "practicals": [...],
    #   "section_approvals": {"preamble": bool, ...},
    #   "import_audit": {...},
    # }
    content = Column(JSON, default=dict, nullable=False)

    approved_at = Column(DateTime(timezone=True), nullable=True)
    approved_by = Column(String, nullable=True)
    notes = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
