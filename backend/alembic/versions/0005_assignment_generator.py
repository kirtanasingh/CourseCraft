"""assignment generator tables

Revision ID: 0005_assignment_generator
Revises: 0004_withdraw_cluster_subj
Create Date: 2026-12-07 15:10:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0005_assignment_generator"
down_revision: Union[str, None] = "0004_withdraw_cluster_subj"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing_tables = set(insp.get_table_names())

    if "assignment_batches" not in existing_tables:
        op.create_table(
            "assignment_batches",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("course_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("title", sa.String(length=300), nullable=False),
            sa.Column("assignment_type", sa.String(length=120), nullable=True),
            sa.Column("module_scope", sa.String(length=500), nullable=True),
            sa.Column("co_target", sa.String(length=120), nullable=True),
            sa.Column("mode", sa.String(length=64), nullable=False, server_default="Individual"),
            sa.Column("total_marks", sa.Integer(), nullable=True),
            sa.Column("marks_suggested", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("marks_source", sa.String(length=64), nullable=True),
            sa.Column("duration", sa.String(length=200), nullable=False, server_default="1 week from date of issue"),
            sa.Column("issue_date", sa.String(length=64), nullable=True),
            sa.Column("deadline_date", sa.String(length=64), nullable=True),
            sa.Column("extra_options", sa.JSON(), nullable=True),
            sa.Column("design_json", sa.JSON(), nullable=True),
            sa.Column("allocator_seed", sa.Integer(), nullable=False),
            sa.Column("allocator_stats", sa.JSON(), nullable=True),
            sa.Column("status", sa.String(length=64), nullable=False, server_default="created"),
            sa.Column("total_students", sa.Integer(), nullable=False),
            sa.Column("job_id", sa.String(length=128), nullable=True),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_assignment_batches_course_id", "assignment_batches", ["course_id"])
        op.create_index("ix_assignment_batches_user_id", "assignment_batches", ["user_id"])

    if "assignment_divisions" not in existing_tables:
        op.create_table(
            "assignment_divisions",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("batch_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("assignment_batches.id", ondelete="CASCADE"), nullable=False),
            sa.Column("division_index", sa.Integer(), nullable=False),
            sa.Column("division_name", sa.String(length=120), nullable=False),
            sa.Column("student_count", sa.Integer(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.UniqueConstraint("batch_id", "division_name", name="uq_assignment_div_batch_name"),
        )
        op.create_index("ix_assignment_divisions_batch_id", "assignment_divisions", ["batch_id"])

    if "assignment_items" not in existing_tables:
        op.create_table(
            "assignment_items",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("batch_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("assignment_batches.id", ondelete="CASCADE"), nullable=False),
            sa.Column("division_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("assignment_divisions.id", ondelete="CASCADE"), nullable=False),
            sa.Column("global_index", sa.Integer(), nullable=False),
            sa.Column("division_student_index", sa.Integer(), nullable=False),
            sa.Column("student_identifier", sa.String(length=160), nullable=False),
            sa.Column("tuple_json", sa.JSON(), nullable=True),
            sa.Column("tuple_hash", sa.String(length=64), nullable=True),
            sa.Column("difficulty_tier", sa.Float(), nullable=True),
            sa.Column("scenario_text", sa.Text(), nullable=True),
            sa.Column("current_version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("status", sa.String(length=64), nullable=False, server_default="pending_design"),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("batch_id", "student_identifier", name="uq_assignment_item_batch_ident"),
        )
        op.create_index("ix_assignment_items_batch_id", "assignment_items", ["batch_id"])
        op.create_index("ix_assignment_items_division_id", "assignment_items", ["division_id"])
        op.create_index("ix_assignment_items_tuple_hash", "assignment_items", ["tuple_hash"])

    if "assignment_item_versions" not in existing_tables:
        op.create_table(
            "assignment_item_versions",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("item_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("assignment_items.id", ondelete="CASCADE"), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("tuple_json", sa.JSON(), nullable=True),
            sa.Column("tuple_hash", sa.String(length=64), nullable=True),
            sa.Column("difficulty_tier", sa.Float(), nullable=True),
            sa.Column("scenario_text", sa.Text(), nullable=True),
            sa.Column("design_snapshot", sa.JSON(), nullable=True),
            sa.Column("docx_path", sa.String(length=500), nullable=True),
            sa.Column("pdf_path", sa.String(length=500), nullable=True),
            sa.Column("created_by_action", sa.String(length=64), nullable=False, server_default="batch_created"),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.UniqueConstraint("item_id", "version", name="uq_assignment_item_ver_num"),
        )
        op.create_index("ix_assignment_item_versions_item_id", "assignment_item_versions", ["item_id"])


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    existing_tables = set(insp.get_table_names())

    if "assignment_item_versions" in existing_tables:
        op.drop_table("assignment_item_versions")
    if "assignment_items" in existing_tables:
        op.drop_table("assignment_items")
    if "assignment_divisions" in existing_tables:
        op.drop_table("assignment_divisions")
    if "assignment_batches" in existing_tables:
        op.drop_table("assignment_batches")
