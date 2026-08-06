"""add autocomplete and remediation assistance runs

Revision ID: 0004_assistance_agents
Revises: 0003_knowledge_and_writer
Create Date: 2026-08-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_assistance_agents"
down_revision: str | None = "0003_knowledge_and_writer"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "assistance_runs",
        sa.Column("action_type", sa.String(length=50), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("document_type_key", sa.String(length=100), nullable=False),
        sa.Column("document_level", sa.String(length=100), nullable=False),
        sa.Column("authority_config_key", sa.String(length=150), nullable=False),
        sa.Column("source_rule_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("input_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("plan_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("output_markdown", sa.Text(), nullable=True),
        sa.Column("patches_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("validation_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("result_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["source_rule_run_id"], ["rule_runs.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["validation_run_id"], ["rule_runs.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_assistance_runs_action_type"),
        "assistance_runs",
        ["action_type"],
        unique=False,
    )
    op.create_index(
        op.f("ix_assistance_runs_status"),
        "assistance_runs",
        ["status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_assistance_runs_document_type_key"),
        "assistance_runs",
        ["document_type_key"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_assistance_runs_document_type_key"), table_name="assistance_runs")
    op.drop_index(op.f("ix_assistance_runs_status"), table_name="assistance_runs")
    op.drop_index(op.f("ix_assistance_runs_action_type"), table_name="assistance_runs")
    op.drop_table("assistance_runs")
