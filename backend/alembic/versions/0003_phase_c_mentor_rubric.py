"""Add rubric_scores JSON column to review_submissions

Revision ID: 0003_phase_c_mentor_rubric
Revises: 0002_phase_a_is_demo_flags
Create Date: 2026-12-05 08:20:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0003_phase_c_mentor_rubric"
down_revision = "0002_phase_a_is_demo_flags"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "review_submissions" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("review_submissions")}
        if "rubric_scores" not in cols:
            op.add_column("review_submissions", sa.Column("rubric_scores", sa.JSON(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "review_submissions" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("review_submissions")}
        if "rubric_scores" in cols:
            op.drop_column("review_submissions", "rubric_scores")
