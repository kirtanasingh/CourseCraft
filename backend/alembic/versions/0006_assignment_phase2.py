"""assignment generator phase 2 columns

Revision ID: 0006_assignment_phase2
Revises: 0005_assignment_generator
Create Date: 2026-12-07 15:45:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006_assignment_phase2"
down_revision: Union[str, None] = "0005_assignment_generator"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "assignment_batches" not in set(insp.get_table_names()):
        return

    cols = {c["name"] for c in insp.get_columns("assignment_batches")}
    if "design_version" not in cols:
        op.add_column(
            "assignment_batches",
            sa.Column("design_version", sa.Integer(), nullable=False, server_default="0"),
        )
    if "design_history" not in cols:
        op.add_column(
            "assignment_batches",
            sa.Column("design_history", sa.JSON(), nullable=True),
        )
    if "validation_report" not in cols:
        op.add_column(
            "assignment_batches",
            sa.Column("validation_report", sa.JSON(), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "assignment_batches" not in set(insp.get_table_names()):
        return

    cols = {c["name"] for c in insp.get_columns("assignment_batches")}
    if "validation_report" in cols:
        op.drop_column("assignment_batches", "validation_report")
    if "design_history" in cols:
        op.drop_column("assignment_batches", "design_history")
    if "design_version" in cols:
        op.drop_column("assignment_batches", "design_version")
