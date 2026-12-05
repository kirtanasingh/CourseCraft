import uuid

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, JSON, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.core.database import Base


class Course(Base):
    __tablename__ = "courses"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    course_name = Column(String, nullable=False)
    course_code = Column(String, nullable=True)
    semester = Column(String, nullable=True)
    academic_year = Column(String, nullable=True)
    program = Column(String, nullable=True)
    department = Column(String, nullable=True)
    cluster_id = Column(UUID(as_uuid=True), ForeignKey("clusters.id", ondelete="SET NULL"), nullable=True, index=True)
    is_demo = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    teaching_hours = Column(Integer, nullable=True)
    credits = Column(Integer, nullable=True)
    prerequisites = Column(Text, nullable=True)
    status = Column(String, default="draft")
    syllabus_path = Column(String, nullable=True)
    marking_scheme_path = Column(String, nullable=True)
    raw_syllabus_text = Column(Text, nullable=True)
    raw_marking_text = Column(Text, nullable=True)
    context_snapshot = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())