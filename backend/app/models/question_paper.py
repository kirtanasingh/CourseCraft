import uuid
from sqlalchemy import Column, DateTime, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from app.core.database import Base

class ReferenceMaterial(Base):
    __tablename__ = "reference_materials"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    course_id = Column(UUID(as_uuid=True), ForeignKey("courses.id"), nullable=False)
    session_id = Column(String, nullable=True)  # scoped upload session
    filename = Column(String, nullable=False)
    file_path = Column(String, nullable=False)
    file_type = Column(String, default="reference_book")  # textbook, reference_book, slides
    modules_covered = Column(JSON, default=list)  # e.g. ["Module 1", "Module 2"]
    status = Column(String, default="uploaded")  # uploaded, processing, ready, partial, error
    error_message = Column(Text, nullable=True)
    scanned_pages = Column(JSON, default=list)  # list of scanned/unreadable page numbers
    analysis_metadata = Column(JSON, default=dict)  # modules, topics, content types, confidence
    extracted_text = Column(Text, nullable=True)
    chunks = Column(JSON, default=list)  # list of chunk dicts
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

class QuestionPaper(Base):
    __tablename__ = "question_papers"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    course_id = Column(UUID(as_uuid=True), ForeignKey("courses.id"), nullable=False)
    title = Column(String, nullable=True)  # Subject + Exam Type + Date
    exam_type = Column(String, default="MSE-2")  # MSE-1, MSE-2, ESE
    exam_date = Column(String, nullable=True)
    duration = Column(String, default="45 min")
    total_marks = Column(Integer, default=20)
    version = Column(Integer, default=1)
    status = Column(String, default="Draft")  # Draft, Needs edits, Approved, Exported
    structure_settings = Column(JSON, default=dict)
    questions = Column(JSON, default=list)  # list of question objects
    source_files = Column(JSON, default=list)  # list of source filenames
    audit_data = Column(JSON, default=dict)  # associated audit configuration & results
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

class QuestionPaperWorkflowDraft(Base):
    __tablename__ = "question_paper_workflow_drafts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    course_id = Column(UUID(as_uuid=True), ForeignKey("courses.id"), nullable=False)
    session_id = Column(String, nullable=False)
    current_stage = Column(String, default="upload")  # upload, summary, blueprint, questions
    uploaded_files = Column(JSON, default=list)
    analysis_summary = Column(JSON, default=dict)
    blueprint_config = Column(JSON, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

