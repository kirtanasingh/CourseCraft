"""Add withdrawn review status/event and cluster_subjects table

Revision ID: 0004_withdraw_and_cluster_subjects
Revises: 0003_phase_c_mentor_rubric
Create Date: 2026-12-06 21:00:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0004_withdraw_cluster_subj"
down_revision = "0003_phase_c_mentor_rubric"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing_tables = set(insp.get_table_names())

    if "review_submissions" in existing_tables:
        op.execute(sa.text("ALTER TABLE review_submissions DROP CONSTRAINT IF EXISTS ck_review_submission_status"))
        op.create_check_constraint(
            "ck_review_submission_status",
            "review_submissions",
            "status IN ('submitted', 'under_review', 'changes_requested', 'resubmitted', 'approved', 'withdrawn')",
        )

    if "review_events" in existing_tables:
        op.execute(sa.text("ALTER TABLE review_events DROP CONSTRAINT IF EXISTS ck_review_event_type"))
        op.create_check_constraint(
            "ck_review_event_type",
            "review_events",
            "event IN ('submitted', 'opened', 'commented', 'rated', 'changes_requested', 'resubmitted', 'approved', 'replied', 'withdrawn')",
        )

    if "cluster_subjects" not in existing_tables:
        op.create_table(
            "cluster_subjects",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("department", sa.String(120), nullable=False, server_default="Information Technology"),
            sa.Column("subject_prefix", sa.String(40), nullable=False),
            sa.Column("subject_title", sa.String(200), nullable=True),
            sa.Column("cluster_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("clusters.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("department", "subject_prefix", name="uq_cluster_subjects_dept_prefix"),
        )
        op.create_index("ix_cluster_subjects_department", "cluster_subjects", ["department"])
        op.create_index("ix_cluster_subjects_subject_prefix", "cluster_subjects", ["subject_prefix"])
        op.create_index("ix_cluster_subjects_cluster_id", "cluster_subjects", ["cluster_id"])


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing_tables = set(insp.get_table_names())

    if "cluster_subjects" in existing_tables:
        op.drop_table("cluster_subjects")

    if "review_submissions" in existing_tables:
        op.execute(sa.text("ALTER TABLE review_submissions DROP CONSTRAINT IF EXISTS ck_review_submission_status"))
        op.create_check_constraint(
            "ck_review_submission_status",
            "review_submissions",
            "status IN ('submitted', 'under_review', 'changes_requested', 'resubmitted', 'approved')",
        )

    if "review_events" in existing_tables:
        op.execute(sa.text("ALTER TABLE review_events DROP CONSTRAINT IF EXISTS ck_review_event_type"))
        op.create_check_constraint(
            "ck_review_event_type",
            "review_events",
            "event IN ('submitted', 'opened', 'commented', 'rated', 'changes_requested', 'resubmitted', 'approved', 'replied')",
        )
