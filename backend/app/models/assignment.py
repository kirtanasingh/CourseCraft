import uuid

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base


class AssignmentBatch(Base):
    """Represents a faculty-initiated assignment generation batch for a course cohort."""

    __tablename__ = "assignment_batches"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    course_id = Column(UUID(as_uuid=True), ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    title = Column(String(300), nullable=False)
    assignment_type = Column(String(120), nullable=True)
    module_scope = Column(String(500), nullable=True)
    co_target = Column(String(120), nullable=True)
    mode = Column(String(64), nullable=False, default="Individual", server_default="Individual")

    total_marks = Column(Integer, nullable=True)
    marks_suggested = Column(Boolean, nullable=False, default=True, server_default=text("true"))
    marks_source = Column(String(64), nullable=True)

    duration = Column(String(200), nullable=False, default="1 week from date of issue", server_default="1 week from date of issue")
    issue_date = Column(String(64), nullable=True)
    deadline_date = Column(String(64), nullable=True)
    extra_options = Column(JSON, nullable=True)

    design_json = Column(JSON, nullable=True)
    design_version = Column(Integer, nullable=False, default=0, server_default="0")
    design_history = Column(JSON, nullable=True)
    allocator_seed = Column(Integer, nullable=False)
    allocator_stats = Column(JSON, nullable=True)
    validation_report = Column(JSON, nullable=True)
    content_validation_report = Column(JSON, nullable=True)
    content_progress = Column(JSON, nullable=True)
    export_validation_report = Column(JSON, nullable=True)
    export_metadata = Column(JSON, nullable=True)

    status = Column(String(64), nullable=False, default="created", server_default="created")
    total_students = Column(Integer, nullable=False)
    job_id = Column(String(128), nullable=True)
    error = Column(Text, nullable=True)
    error_code = Column(String(64), nullable=True)
    user_message = Column(Text, nullable=True)
    technical_detail = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    divisions = relationship(
        "AssignmentDivision",
        back_populates="batch",
        cascade="all, delete-orphan",
        order_by="AssignmentDivision.division_index",
    )
    items = relationship(
        "AssignmentItem",
        back_populates="batch",
        cascade="all, delete-orphan",
        order_by="AssignmentItem.global_index",
    )


class AssignmentDivision(Base):
    """Represents a logical cohort division (no student PII stored)."""

    __tablename__ = "assignment_divisions"
    __table_args__ = (
        UniqueConstraint("batch_id", "division_name", name="uq_assignment_div_batch_name"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    batch_id = Column(UUID(as_uuid=True), ForeignKey("assignment_batches.id", ondelete="CASCADE"), nullable=False, index=True)
    division_index = Column(Integer, nullable=False)
    division_name = Column(String(120), nullable=False)
    student_count = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    batch = relationship("AssignmentBatch", back_populates="divisions")
    items = relationship(
        "AssignmentItem",
        back_populates="division",
        cascade="all, delete-orphan",
        order_by="AssignmentItem.division_student_index",
    )


class AssignmentItem(Base):
    """Represents a single anonymous student's personalised assignment slot."""

    __tablename__ = "assignment_items"
    __table_args__ = (
        UniqueConstraint("batch_id", "student_identifier", name="uq_assignment_item_batch_ident"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    batch_id = Column(UUID(as_uuid=True), ForeignKey("assignment_batches.id", ondelete="CASCADE"), nullable=False, index=True)
    division_id = Column(UUID(as_uuid=True), ForeignKey("assignment_divisions.id", ondelete="CASCADE"), nullable=False, index=True)

    global_index = Column(Integer, nullable=False)
    division_student_index = Column(Integer, nullable=False)
    student_identifier = Column(String(160), nullable=False)

    tuple_json = Column(JSON, nullable=True)
    tuple_hash = Column(String(64), nullable=True, index=True)
    difficulty_tier = Column(Float, nullable=True)
    scenario_text = Column(Text, nullable=True)
    content_json = Column(JSON, nullable=True)
    content_hash = Column(String(64), nullable=True, index=True)

    current_version = Column(Integer, nullable=False, default=1, server_default="1")
    status = Column(String(64), nullable=False, default="pending_design", server_default="pending_design")
    error = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    batch = relationship("AssignmentBatch", back_populates="items")
    division = relationship("AssignmentDivision", back_populates="items")
    versions = relationship(
        "AssignmentItemVersion",
        back_populates="item",
        cascade="all, delete-orphan",
        order_by="AssignmentItemVersion.version",
    )


class AssignmentItemVersion(Base):
    """Immutable snapshot history for an individual student assignment item."""

    __tablename__ = "assignment_item_versions"
    __table_args__ = (
        UniqueConstraint("item_id", "version", name="uq_assignment_item_ver_num"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    item_id = Column(UUID(as_uuid=True), ForeignKey("assignment_items.id", ondelete="CASCADE"), nullable=False, index=True)
    version = Column(Integer, nullable=False)

    tuple_json = Column(JSON, nullable=True)
    tuple_hash = Column(String(64), nullable=True)
    difficulty_tier = Column(Float, nullable=True)
    scenario_text = Column(Text, nullable=True)
    content = Column(JSON, nullable=True)
    content_hash = Column(String(64), nullable=True, index=True)
    design_snapshot = Column(JSON, nullable=True)
    docx_path = Column(String(500), nullable=True)
    pdf_path = Column(String(500), nullable=True)
    created_by_action = Column(String(64), nullable=False, default="batch_created", server_default="batch_created")
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    item = relationship("AssignmentItem", back_populates="versions")
