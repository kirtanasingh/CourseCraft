"""assignment generator phase 4 export columns

Revision ID: 0008_assignment_phase4
Revises: 0007_assignment_phase3
Create Date: 2026-12-07 23:05:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0008_assignment_phase4"
down_revision: Union[str, None] = "0007_assignment_phase3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    if "assignment_batches" in tables:
        bcols = {c["name"] for c in insp.get_columns("assignment_batches")}
        if "export_validation_report" not in bcols:
            op.add_column("assignment_batches", sa.Column("export_validation_report", sa.JSON(), nullable=True))
        if "export_metadata" not in bcols:
            op.add_column("assignment_batches", sa.Column("export_metadata", sa.JSON(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    if "assignment_batches" in tables:
        bcols = {c["name"] for c in insp.get_columns("assignment_batches")}
        if "export_metadata" in bcols:
            op.drop_column("assignment_batches", "export_metadata")
        if "export_validation_report" in bcols:
            op.drop_column("assignment_batches", "export_validation_report")
