"""
SQLAlchemy models for Cluster Mentor review workflow:
- Cluster & ClusterMembership (many faculty and many mentors per cluster; users can hold both roles)
- ReviewSubmission (immutable frozen snapshot per submitted version, independent per document_type)
- ReviewComment (section-anchored comments: suggestion | improvement | required_change, faculty replies, resolve state)
- ReviewEvent (immutable audit timeline)
- Notification (bell/notification feed entries for mentor & faculty workflow triggers)
"""

import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.core.database import Base


class Cluster(Base):
    __tablename__ = "clusters"
    __table_args__ = (
        UniqueConstraint("name", "department", name="uq_clusters_name_dept"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(120), nullable=False, index=True)
    department = Column(String(120), nullable=True)
    description = Column(Text, nullable=True)
    is_demo = Column(Boolean, nullable=False, default=False, server_default=text("false"))
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class ClusterSubject(Base):
    """Maps a department course subject code prefix (without T/P suffix) to ONE primary Cluster."""

    __tablename__ = "cluster_subjects"
    __table_args__ = (
        UniqueConstraint("department", "subject_prefix", name="uq_cluster_subjects_dept_prefix"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    department = Column(String(120), nullable=False, default="Information Technology", index=True)
    subject_prefix = Column(String(40), nullable=False, index=True)
    subject_title = Column(String(200), nullable=True)
    cluster_id = Column(UUID(as_uuid=True), ForeignKey("clusters.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class ClusterMembership(Base):
    __tablename__ = "cluster_memberships"
    __table_args__ = (
        UniqueConstraint("user_id", "cluster_id", "role", name="uq_cluster_membership_user_cluster_role"),
        CheckConstraint("role IN ('faculty', 'mentor')", name="ck_cluster_membership_role"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    cluster_id = Column(UUID(as_uuid=True), ForeignKey("clusters.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String(32), nullable=False)  # faculty | mentor
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class ReviewSubmission(Base):
    __tablename__ = "review_submissions"
    __table_args__ = (
        UniqueConstraint("course_id", "document_type", "version_no", name="uq_review_sub_course_doc_ver"),
        CheckConstraint(
            "status IN ('submitted', 'under_review', 'changes_requested', 'resubmitted', 'approved', 'withdrawn')",
            name="ck_review_submission_status",
        ),
        CheckConstraint("rating IS NULL OR (rating >= 1 AND rating <= 5)", name="ck_review_submission_rating"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    course_id = Column(UUID(as_uuid=True), ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    document_type = Column(String(50), nullable=False, index=True)
    version_no = Column(Integer, nullable=False, default=1)
    snapshot = Column(JSON, nullable=False, default=dict)
    cluster_id = Column(UUID(as_uuid=True), ForeignKey("clusters.id", ondelete="RESTRICT"), nullable=False, index=True)
    faculty_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    mentor_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    status = Column(String(32), nullable=False, default="submitted", index=True)
    rating = Column(Integer, nullable=True)
    rubric_scores = Column(JSON, nullable=True)
    overall_feedback = Column(Text, nullable=True)
    submitted_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    decided_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    previous_submission_id = Column(UUID(as_uuid=True), ForeignKey("review_submissions.id", ondelete="SET NULL"), nullable=True)


class ReviewComment(Base):
    __tablename__ = "review_comments"
    __table_args__ = (
        CheckConstraint("kind IN ('suggestion', 'improvement', 'required_change')", name="ck_review_comment_kind"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    submission_id = Column(UUID(as_uuid=True), ForeignKey("review_submissions.id", ondelete="CASCADE"), nullable=False, index=True)
    section_key = Column(String(120), nullable=False, index=True)
    author_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kind = Column(String(32), nullable=False, default="suggestion")  # suggestion | improvement | required_change
    text = Column(Text, nullable=False)
    resolved = Column(Boolean, nullable=False, default=False)
    faculty_reply = Column(Text, nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ReviewEvent(Base):
    __tablename__ = "review_events"
    __table_args__ = (
        CheckConstraint(
            "event IN ('submitted', 'opened', 'commented', 'rated', 'changes_requested', 'resubmitted', 'approved', 'replied', 'withdrawn')",
            name="ck_review_event_type",
        ),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    submission_id = Column(UUID(as_uuid=True), ForeignKey("review_submissions.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    event = Column(String(40), nullable=False)
    payload = Column(JSON, nullable=True, default=dict)
    at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    submission_id = Column(UUID(as_uuid=True), ForeignKey("review_submissions.id", ondelete="CASCADE"), nullable=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    variant = Column(String(24), nullable=False, default="info")  # info | warning | success | failed
    link = Column(String(255), nullable=True)
    read = Column(Boolean, nullable=False, default=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
