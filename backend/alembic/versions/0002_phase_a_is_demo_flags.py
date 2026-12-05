"""Add is_demo flag on users, courses, and clusters

Revision ID: 0002_phase_a_is_demo_flags
Revises: 0001_cluster_mentor_workflow
Create Date: 2026-12-05 08:05:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_phase_a_is_demo_flags"
down_revision = "0001_cluster_mentor_workflow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing_tables = set(insp.get_table_names())

    for tbl in ("users", "courses", "clusters"):
        if tbl in existing_tables:
            cols = {c["name"] for c in insp.get_columns(tbl)}
            if "is_demo" not in cols:
                op.add_column(
                    tbl,
                    sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.text("false")),
                )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing_tables = set(insp.get_table_names())

    for tbl in ("clusters", "courses", "users"):
        if tbl in existing_tables:
            cols = {c["name"] for c in insp.get_columns(tbl)}
            if "is_demo" in cols:
                op.drop_column(tbl, "is_demo")
