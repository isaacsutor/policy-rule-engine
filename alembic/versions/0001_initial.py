"""Initial policy rule engine schema.

Revision ID: 0001_initial
Revises:
Create Date: 2026-08-04
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)
JSONB = postgresql.JSONB(astext_type=sa.Text())


def timestamp_columns() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "document_types",
        sa.Column("id", UUID, nullable=False),
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("default_authority_config_key", sa.String(length=150), nullable=False),
        *timestamp_columns(),
        sa.PrimaryKeyConstraint("id", name="pk_document_types"),
        sa.UniqueConstraint("key", name="uq_document_types_key"),
    )
    op.create_index("ix_document_types_key", "document_types", ["key"], unique=False)

    op.create_table(
        "section_types",
        sa.Column("id", UUID, nullable=False),
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        *timestamp_columns(),
        sa.PrimaryKeyConstraint("id", name="pk_section_types"),
        sa.UniqueConstraint("key", name="uq_section_types_key"),
    )
    op.create_index("ix_section_types_key", "section_types", ["key"], unique=False)

    op.create_table(
        "business_rules",
        sa.Column("id", UUID, nullable=False),
        sa.Column("rule_key", sa.String(length=150), nullable=False),
        sa.Column("version", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=250), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("severity", sa.String(length=30), nullable=False),
        sa.Column("blocking", sa.Boolean(), nullable=False),
        sa.Column("evaluator_key", sa.String(length=150), nullable=False),
        sa.Column("definition_json", JSONB, nullable=False),
        sa.Column("checksum", sa.String(length=64), nullable=False),
        *timestamp_columns(),
        sa.PrimaryKeyConstraint("id", name="pk_business_rules"),
        sa.UniqueConstraint("rule_key", "version", name="uq_business_rules_key_version"),
    )
    op.create_index("ix_business_rules_rule_key", "business_rules", ["rule_key"], unique=False)
    op.create_index("ix_business_rules_category", "business_rules", ["category"], unique=False)
    op.create_index("ix_business_rules_status", "business_rules", ["status"], unique=False)
    op.create_index("ix_business_rules_evaluator_key", "business_rules", ["evaluator_key"], unique=False)

    op.create_table(
        "rule_applicability",
        sa.Column("id", UUID, nullable=False),
        sa.Column("business_rule_id", UUID, nullable=False),
        sa.Column("document_type_id", UUID, nullable=False),
        sa.Column("section_type_id", UUID, nullable=True),
        sa.Column("target_scope", sa.String(length=30), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("conditions_json", JSONB, nullable=False),
        *timestamp_columns(),
        sa.CheckConstraint(
            "(target_scope = 'document' AND section_type_id IS NULL) OR "
            "(target_scope = 'section' AND section_type_id IS NOT NULL)",
            name="ck_rule_applicability_valid_scope_section_pair",
        ),
        sa.ForeignKeyConstraint(
            ["business_rule_id"], ["business_rules.id"], ondelete="CASCADE",
            name="fk_rule_applicability_business_rule_id_business_rules",
        ),
        sa.ForeignKeyConstraint(
            ["document_type_id"], ["document_types.id"], ondelete="CASCADE",
            name="fk_rule_applicability_document_type_id_document_types",
        ),
        sa.ForeignKeyConstraint(
            ["section_type_id"], ["section_types.id"], ondelete="CASCADE",
            name="fk_rule_applicability_section_type_id_section_types",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rule_applicability"),
    )
    op.create_index(
        "uq_rule_applicability_document_scope",
        "rule_applicability",
        ["business_rule_id", "document_type_id"],
        unique=True,
        postgresql_where=sa.text("section_type_id IS NULL"),
    )
    op.create_index(
        "uq_rule_applicability_section_scope",
        "rule_applicability",
        ["business_rule_id", "document_type_id", "section_type_id"],
        unique=True,
        postgresql_where=sa.text("section_type_id IS NOT NULL"),
    )
    op.create_index(
        "ix_rule_applicability_lookup",
        "rule_applicability",
        ["document_type_id", "section_type_id"],
        unique=False,
    )

    op.create_table(
        "documents",
        sa.Column("id", UUID, nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("document_type_id", UUID, nullable=False),
        sa.Column("document_level", sa.String(length=100), nullable=False),
        sa.Column("metadata_json", JSONB, nullable=False),
        *timestamp_columns(),
        sa.ForeignKeyConstraint(
            ["document_type_id"], ["document_types.id"],
            name="fk_documents_document_type_id_document_types",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_documents"),
    )
    op.create_index("ix_documents_document_type_id", "documents", ["document_type_id"], unique=False)
    op.create_index("ix_documents_document_level", "documents", ["document_level"], unique=False)

    op.create_table(
        "document_revisions",
        sa.Column("id", UUID, nullable=False),
        sa.Column("document_id", UUID, nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("content_json", JSONB, nullable=False),
        sa.Column("change_summary", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=250), nullable=True),
        *timestamp_columns(),
        sa.ForeignKeyConstraint(
            ["document_id"], ["documents.id"], ondelete="CASCADE",
            name="fk_document_revisions_document_id_documents",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_document_revisions"),
        sa.UniqueConstraint("document_id", "revision_number", name="uq_document_revision_number"),
    )

    op.create_table(
        "rule_runs",
        sa.Column("id", UUID, nullable=False),
        sa.Column("document_revision_id", UUID, nullable=True),
        sa.Column("document_type_id", UUID, nullable=False),
        sa.Column("document_level", sa.String(length=100), nullable=False),
        sa.Column("run_mode", sa.String(length=50), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("target_section_ids", JSONB, nullable=False),
        sa.Column("input_snapshot", JSONB, nullable=False),
        sa.Column("rule_snapshot", JSONB, nullable=False),
        sa.Column("summary_json", JSONB, nullable=False),
        sa.Column("authority_config_key", sa.String(length=150), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        *timestamp_columns(),
        sa.ForeignKeyConstraint(
            ["document_revision_id"], ["document_revisions.id"], ondelete="SET NULL",
            name="fk_rule_runs_document_revision_id_document_revisions",
        ),
        sa.ForeignKeyConstraint(
            ["document_type_id"], ["document_types.id"],
            name="fk_rule_runs_document_type_id_document_types",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rule_runs"),
    )
    op.create_index("ix_rule_runs_document_revision_id", "rule_runs", ["document_revision_id"], unique=False)
    op.create_index("ix_rule_runs_document_type_id", "rule_runs", ["document_type_id"], unique=False)
    op.create_index("ix_rule_runs_run_mode", "rule_runs", ["run_mode"], unique=False)
    op.create_index("ix_rule_runs_status", "rule_runs", ["status"], unique=False)

    op.create_table(
        "rule_results",
        sa.Column("id", UUID, nullable=False),
        sa.Column("rule_run_id", UUID, nullable=False),
        sa.Column("business_rule_id", UUID, nullable=False),
        sa.Column("rule_key", sa.String(length=150), nullable=False),
        sa.Column("rule_version", sa.String(length=50), nullable=False),
        sa.Column("rule_name", sa.String(length=250), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=False),
        sa.Column("blocking", sa.Boolean(), nullable=False),
        sa.Column("target_scope", sa.String(length=30), nullable=False),
        sa.Column("target_id", sa.String(length=250), nullable=True),
        sa.Column("section_id", sa.String(length=250), nullable=True),
        sa.Column("section_type_key", sa.String(length=100), nullable=True),
        sa.Column("evaluation_status", sa.String(length=30), nullable=False),
        sa.Column("disposition", sa.String(length=30), nullable=False),
        sa.Column("severity", sa.String(length=30), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("evidence_json", JSONB, nullable=False),
        sa.Column("suggested_actions_json", JSONB, nullable=False),
        sa.Column("evaluator_metadata_json", JSONB, nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        *timestamp_columns(),
        sa.ForeignKeyConstraint(
            ["business_rule_id"], ["business_rules.id"],
            name="fk_rule_results_business_rule_id_business_rules",
        ),
        sa.ForeignKeyConstraint(
            ["rule_run_id"], ["rule_runs.id"], ondelete="CASCADE",
            name="fk_rule_results_rule_run_id_rule_runs",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rule_results"),
    )
    for column in (
        "rule_key",
        "category",
        "target_id",
        "section_id",
        "section_type_key",
        "evaluation_status",
        "disposition",
        "fingerprint",
    ):
        op.create_index(f"ix_rule_results_{column}", "rule_results", [column], unique=False)


def downgrade() -> None:
    op.drop_table("rule_results")
    op.drop_table("rule_runs")
    op.drop_table("document_revisions")
    op.drop_table("documents")
    op.drop_table("rule_applicability")
    op.drop_table("business_rules")
    op.drop_table("section_types")
    op.drop_table("document_types")
