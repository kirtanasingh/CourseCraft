"""Add Cluster Mentor review workflow tables and roles/cluster columns

Revision ID: 0001_cluster_mentor_workflow
Revises:
Create Date: 2026-12-04 23:02:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_cluster_mentor_workflow"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing_tables = set(insp.get_table_names())

    # On a brand-new empty DB where Base.metadata.create_all has not yet run,
    # bootstrap core tables first so subsequent FK tables & ALTERs succeed cleanly.
    if "users" not in existing_tables or "courses" not in existing_tables:
        if bind.dialect.name == "postgresql":
            with bind.begin_nested():
                try:
                    bind.execute(sa.text("CREATE EXTENSION IF NOT EXISTS vector"))
                except Exception:
                    pass
        from app.core.database import Base
        import app.models  # noqa: F401
        Base.metadata.create_all(bind=bind, checkfirst=True)
        insp = sa.inspect(bind)
        existing_tables = set(insp.get_table_names())

    if "clusters" not in existing_tables:
        op.create_table(
            "clusters",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("department", sa.String(120), nullable=True),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("name", "department", name="uq_clusters_name_dept"),
        )
        op.create_index("ix_clusters_name", "clusters", ["name"])

    user_cols = {c["name"] for c in insp.get_columns("users")} if "users" in existing_tables else set()
    if "users" in existing_tables and "roles" not in user_cols:
        op.add_column("users", sa.Column("roles", sa.JSON(), nullable=False, server_default=sa.text("'[\"faculty\"]'")))

    course_cols = {c["name"] for c in insp.get_columns("courses")} if "courses" in existing_tables else set()
    if "courses" in existing_tables and "cluster_id" not in course_cols:
        op.add_column(
            "courses",
            sa.Column("cluster_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("clusters.id", ondelete="SET NULL"), nullable=True),
        )
        op.create_index("ix_courses_cluster_id", "courses", ["cluster_id"])

    if "cluster_memberships" not in existing_tables:
        op.create_table(
            "cluster_memberships",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("cluster_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("clusters.id", ondelete="CASCADE"), nullable=False),
            sa.Column("role", sa.String(32), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.UniqueConstraint("user_id", "cluster_id", "role", name="uq_cluster_membership_user_cluster_role"),
            sa.CheckConstraint("role IN ('faculty', 'mentor')", name="ck_cluster_membership_role"),
        )
        op.create_index("ix_cluster_memberships_user_id", "cluster_memberships", ["user_id"])
        op.create_index("ix_cluster_memberships_cluster_id", "cluster_memberships", ["cluster_id"])

    if "review_submissions" not in existing_tables:
        op.create_table(
            "review_submissions",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("course_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("document_type", sa.String(50), nullable=False),
            sa.Column("version_no", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("snapshot", sa.JSON(), nullable=False),
            sa.Column("cluster_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("clusters.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("faculty_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("mentor_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("status", sa.String(32), nullable=False, server_default="submitted"),
            sa.Column("rating", sa.Integer(), nullable=True),
            sa.Column("overall_feedback", sa.Text(), nullable=True),
            sa.Column("submitted_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("previous_submission_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("review_submissions.id", ondelete="SET NULL"), nullable=True),
            sa.UniqueConstraint("course_id", "document_type", "version_no", name="uq_review_sub_course_doc_ver"),
            sa.CheckConstraint(
                "status IN ('submitted', 'under_review', 'changes_requested', 'resubmitted', 'approved')",
                name="ck_review_submission_status",
            ),
            sa.CheckConstraint("rating IS NULL OR (rating >= 1 AND rating <= 5)", name="ck_review_submission_rating"),
        )
        op.create_index("ix_review_submissions_course_id", "review_submissions", ["course_id"])
        op.create_index("ix_review_submissions_document_type", "review_submissions", ["document_type"])
        op.create_index("ix_review_submissions_cluster_id", "review_submissions", ["cluster_id"])
        op.create_index("ix_review_submissions_faculty_id", "review_submissions", ["faculty_id"])
        op.create_index("ix_review_submissions_mentor_id", "review_submissions", ["mentor_id"])
        op.create_index("ix_review_submissions_status", "review_submissions", ["status"])

    if "review_comments" not in existing_tables:
        op.create_table(
            "review_comments",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("submission_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("review_submissions.id", ondelete="CASCADE"), nullable=False),
            sa.Column("section_key", sa.String(120), nullable=False),
            sa.Column("author_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("kind", sa.String(32), nullable=False, server_default="suggestion"),
            sa.Column("text", sa.Text(), nullable=False),
            sa.Column("resolved", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("faculty_reply", sa.Text(), nullable=True),
            sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.CheckConstraint("kind IN ('suggestion', 'improvement', 'required_change')", name="ck_review_comment_kind"),
        )
        op.create_index("ix_review_comments_submission_id", "review_comments", ["submission_id"])
        op.create_index("ix_review_comments_section_key", "review_comments", ["section_key"])

    if "review_events" not in existing_tables:
        op.create_table(
            "review_events",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("submission_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("review_submissions.id", ondelete="CASCADE"), nullable=False),
            sa.Column("actor_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("event", sa.String(40), nullable=False),
            sa.Column("payload", sa.JSON(), nullable=True),
            sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.CheckConstraint(
                "event IN ('submitted', 'opened', 'commented', 'rated', 'changes_requested', 'resubmitted', 'approved', 'replied')",
                name="ck_review_event_type",
            ),
        )
        op.create_index("ix_review_events_submission_id", "review_events", ["submission_id"])

    if "notifications" not in existing_tables:
        op.create_table(
            "notifications",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("submission_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("review_submissions.id", ondelete="CASCADE"), nullable=True),
            sa.Column("title", sa.String(200), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("variant", sa.String(24), nullable=False, server_default="info"),
            sa.Column("link", sa.String(255), nullable=True),
            sa.Column("read", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_notifications_user_id", "notifications", ["user_id"])
        op.create_index("ix_notifications_read", "notifications", ["read"])


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing_tables = set(insp.get_table_names())

    for tbl in ("notifications", "review_events", "review_comments", "review_submissions", "cluster_memberships"):
        if tbl in existing_tables:
            op.drop_table(tbl)

    if "courses" in existing_tables:
        course_cols = {c["name"] for c in insp.get_columns("courses")}
        if "cluster_id" in course_cols:
            op.drop_column("courses", "cluster_id")
    if "users" in existing_tables:
        user_cols = {c["name"] for c in insp.get_columns("users")}
        if "roles" in user_cols:
            op.drop_column("users", "roles")
    if "clusters" in existing_tables:
        op.drop_table("clusters")
