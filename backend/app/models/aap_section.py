import uuid

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, JSON, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.core.database import Base


class AAPSection(Base):
    __tablename__ = "aap_sections"
    __table_args__ = (
        UniqueConstraint("course_id", "document_type", "section_key", name="uq_aap_sections_course_doc_key"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    course_id = Column(UUID(as_uuid=True), ForeignKey("courses.id"), nullable=False)
    section_key = Column(String, nullable=False)
    document_type = Column(String(50), default="aap", nullable=False, index=True)
    content = Column(JSON, nullable=True)
    faculty_override = Column(JSON, nullable=True)
    status = Column(String, default="pending")
    approved = Column(Boolean, default=False)
    version = Column(Integer, default=1)
    agent_number = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())