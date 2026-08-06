"""Make drafts the aggregate root for rules, writing, and assistance.

Revision ID: 0005_draft_aggregate_context
Revises: 0004_assistance_agents
Create Date: 2026-08-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_draft_aggregate_context"
down_revision: str | None = "0004_assistance_agents"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)
JSONB = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    op.create_table(
        "draft_knowledge_sources",
        sa.Column("document_id", UUID, nullable=False),
        sa.Column("knowledge_source_id", UUID, nullable=False),
        sa.Column("role", sa.String(length=80), nullable=False, server_default="grounding"),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "include_related_sources", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
        sa.Column("metadata_json", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("id", UUID, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["knowledge_source_id"], ["knowledge_sources.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "document_id", "knowledge_source_id", name="uq_draft_knowledge_source"
        ),
    )
    op.create_index(
        "ix_draft_knowledge_sources_document_id",
        "draft_knowledge_sources",
        ["document_id"],
    )
    op.create_index(
        "ix_draft_knowledge_sources_knowledge_source_id",
        "draft_knowledge_sources",
        ["knowledge_source_id"],
    )

    op.create_table(
        "draft_materials",
        sa.Column("document_id", UUID, nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("raw_format", sa.String(length=50), nullable=False, server_default="markdown"),
        sa.Column("material_kind", sa.String(length=80), nullable=False, server_default="reference"),
        sa.Column(
            "authority_class",
            sa.String(length=120),
            nullable=False,
            server_default="user_provided_material",
        ),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="active"),
        sa.Column("metadata_json", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("id", UUID, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_draft_materials_document_id", "draft_materials", ["document_id"])
    op.create_index("ix_draft_materials_status", "draft_materials", ["status"])

    for table in ("rule_runs", "writing_runs", "assistance_runs"):
        op.add_column(table, sa.Column("document_id", UUID, nullable=True))
        op.create_foreign_key(
            f"fk_{table}_document_id_documents",
            table,
            "documents",
            ["document_id"],
            ["id"],
            ondelete="SET NULL",
        )
        op.create_index(f"ix_{table}_document_id", table, ["document_id"])

    for table in ("writing_runs", "assistance_runs"):
        op.add_column(table, sa.Column("document_revision_id", UUID, nullable=True))
        op.create_foreign_key(
            f"fk_{table}_document_revision_id_document_revisions",
            table,
            "document_revisions",
            ["document_revision_id"],
            ["id"],
            ondelete="SET NULL",
        )
        op.create_index(
            f"ix_{table}_document_revision_id", table, ["document_revision_id"]
        )

    # Existing checklist runs already reference revisions; backfill their draft IDs.
    op.execute(
        """
        UPDATE rule_runs AS rr
        SET document_id = dr.document_id
        FROM document_revisions AS dr
        WHERE rr.document_revision_id = dr.id
          AND rr.document_id IS NULL
        """
    )


def downgrade() -> None:
    for table in ("assistance_runs", "writing_runs"):
        op.drop_index(f"ix_{table}_document_revision_id", table_name=table)
        op.drop_constraint(
            f"fk_{table}_document_revision_id_document_revisions", table, type_="foreignkey"
        )
        op.drop_column(table, "document_revision_id")

    for table in ("assistance_runs", "writing_runs", "rule_runs"):
        op.drop_index(f"ix_{table}_document_id", table_name=table)
        op.drop_constraint(f"fk_{table}_document_id_documents", table, type_="foreignkey")
        op.drop_column(table, "document_id")

    op.drop_index("ix_draft_materials_status", table_name="draft_materials")
    op.drop_index("ix_draft_materials_document_id", table_name="draft_materials")
    op.drop_table("draft_materials")
    op.drop_index(
        "ix_draft_knowledge_sources_knowledge_source_id",
        table_name="draft_knowledge_sources",
    )
    op.drop_index(
        "ix_draft_knowledge_sources_document_id", table_name="draft_knowledge_sources"
    )
    op.drop_table("draft_knowledge_sources")
