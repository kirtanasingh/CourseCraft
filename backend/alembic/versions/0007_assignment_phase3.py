"""assignment generator phase 3 content columns

Revision ID: 0007_assignment_phase3
Revises: 0006_assignment_phase2
Create Date: 2026-12-07 19:20:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0007_assignment_phase3"
down_revision: Union[str, None] = "0006_assignment_phase2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    if "assignment_batches" in tables:
        bcols = {c["name"] for c in insp.get_columns("assignment_batches")}
        if "content_validation_report" not in bcols:
            op.add_column("assignment_batches", sa.Column("content_validation_report", sa.JSON(), nullable=True))
        if "content_progress" not in bcols:
            op.add_column("assignment_batches", sa.Column("content_progress", sa.JSON(), nullable=True))

    if "assignment_items" in tables:
        icols = {c["name"] for c in insp.get_columns("assignment_items")}
        if "content_json" not in icols:
            op.add_column("assignment_items", sa.Column("content_json", sa.JSON(), nullable=True))
        if "content_hash" not in icols:
            op.add_column("assignment_items", sa.Column("content_hash", sa.String(length=64), nullable=True))
            op.create_index("ix_assignment_items_content_hash", "assignment_items", ["content_hash"])

    if "assignment_item_versions" in tables:
        vcols = {c["name"] for c in insp.get_columns("assignment_item_versions")}
        if "content" not in vcols:
            op.add_column("assignment_item_versions", sa.Column("content", sa.JSON(), nullable=True))
        if "content_hash" not in vcols:
            op.add_column("assignment_item_versions", sa.Column("content_hash", sa.String(length=64), nullable=True))
            op.create_index("ix_assignment_item_versions_content_hash", "assignment_item_versions", ["content_hash"])


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    if "assignment_item_versions" in tables:
        vcols = {c["name"] for c in insp.get_columns("assignment_item_versions")}
        if "content_hash" in vcols:
            op.drop_index("ix_assignment_item_versions_content_hash", table_name="assignment_item_versions")
            op.drop_column("assignment_item_versions", "content_hash")
        if "content" in vcols:
            op.drop_column("assignment_item_versions", "content")

    if "assignment_items" in tables:
        icols = {c["name"] for c in insp.get_columns("assignment_items")}
        if "content_hash" in icols:
            op.drop_index("ix_assignment_items_content_hash", table_name="assignment_items")
            op.drop_column("assignment_items", "content_hash")
        if "content_json" in icols:
            op.drop_column("assignment_items", "content_json")

    if "assignment_batches" in tables:
        bcols = {c["name"] for c in insp.get_columns("assignment_batches")}
        if "content_progress" in bcols:
            op.drop_column("assignment_batches", "content_progress")
        if "content_validation_report" in bcols:
            op.drop_column("assignment_batches", "content_validation_report")
