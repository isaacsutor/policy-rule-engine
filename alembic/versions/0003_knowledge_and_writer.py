"""Add knowledge repository, definitions, pgvector search, and writing runs.

Revision ID: 0003_knowledge_and_writer
Revises: 0002_markdown_revisions
Create Date: 2026-08-06
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0003_knowledge_and_writer"
down_revision: str | None = "0002_markdown_revisions"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

JSONB = postgresql.JSONB(astext_type=sa.Text())
UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "knowledge_sources",
        sa.Column("collection_key", sa.String(120), nullable=False),
        sa.Column("source_key", sa.String(250), nullable=False),
        sa.Column("version", sa.String(80), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("source_kind", sa.String(100), nullable=False),
        sa.Column("authority_class", sa.String(120), nullable=False),
        sa.Column("status", sa.String(50), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=True),
        sa.Column("expiration_date", sa.Date(), nullable=True),
        sa.Column("raw_format", sa.String(50), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("metadata_json", JSONB, nullable=False),
        sa.Column("supersedes_source_id", UUID, nullable=True),
        sa.Column("id", UUID, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["supersedes_source_id"], ["knowledge_sources.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("collection_key", "source_key", "version", name="uq_knowledge_source_version"),
    )
    op.create_index("ix_knowledge_sources_collection_key", "knowledge_sources", ["collection_key"])
    op.create_index("ix_knowledge_sources_source_key", "knowledge_sources", ["source_key"])
    op.create_index("ix_knowledge_sources_source_kind", "knowledge_sources", ["source_kind"])
    op.create_index("ix_knowledge_sources_status", "knowledge_sources", ["status"])
    op.create_index("ix_knowledge_sources_authority_class", "knowledge_sources", ["authority_class"])
    op.create_index("ix_knowledge_sources_checksum", "knowledge_sources", ["checksum"])
    op.create_index("ix_knowledge_sources_status_authority", "knowledge_sources", ["status", "authority_class"])

    op.create_table(
        "knowledge_chunks",
        sa.Column("source_id", UUID, nullable=False),
        sa.Column("chunk_key", sa.String(250), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("heading_path_json", JSONB, nullable=False),
        sa.Column("location_json", JSONB, nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=True),
        sa.Column("metadata_json", JSONB, nullable=False),
        sa.Column(
            "search_vector",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('english', coalesce(text, ''))", persisted=True),
            nullable=False,
        ),
        sa.Column("embedding", sa.Text(), nullable=True),
        sa.Column("embedding_model", sa.String(150), nullable=True),
        sa.Column("id", UUID, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["source_id"], ["knowledge_sources.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_id", "chunk_key", name="uq_knowledge_chunk_key"),
    )
    # Alembic does not have a portable pgvector type; replace the temporary text column.
    op.drop_column("knowledge_chunks", "embedding")
    op.execute("ALTER TABLE knowledge_chunks ADD COLUMN embedding vector(768)")
    op.create_index("ix_knowledge_chunks_source_ordinal", "knowledge_chunks", ["source_id", "ordinal"])
    op.create_index("ix_knowledge_chunks_search_vector", "knowledge_chunks", ["search_vector"], postgresql_using="gin")
    op.execute(
        "CREATE INDEX ix_knowledge_chunks_embedding_hnsw ON knowledge_chunks "
        "USING hnsw (embedding vector_cosine_ops)"
    )

    op.create_table(
        "knowledge_source_relationships",
        sa.Column("source_id", UUID, nullable=False),
        sa.Column("related_source_id", UUID, nullable=False),
        sa.Column("relationship_type", sa.String(80), nullable=False),
        sa.Column("metadata_json", JSONB, nullable=False),
        sa.Column("id", UUID, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["source_id"], ["knowledge_sources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["related_source_id"], ["knowledge_sources.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_id", "related_source_id", "relationship_type", name="uq_source_relationship"),
    )
    op.create_index("ix_knowledge_source_relationships_relationship_type", "knowledge_source_relationships", ["relationship_type"])

    op.create_table(
        "definition_entries",
        sa.Column("term", sa.String(300), nullable=False),
        sa.Column("normalized_term", sa.String(300), nullable=False),
        sa.Column("aliases_json", JSONB, nullable=False),
        sa.Column("definition", sa.Text(), nullable=False),
        sa.Column("source_id", UUID, nullable=False),
        sa.Column("chunk_id", UUID, nullable=True),
        sa.Column("authority_class", sa.String(120), nullable=False),
        sa.Column("status", sa.String(50), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=True),
        sa.Column("metadata_json", JSONB, nullable=False),
        sa.Column("id", UUID, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["source_id"], ["knowledge_sources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["chunk_id"], ["knowledge_chunks.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_definition_entries_normalized_term", "definition_entries", ["normalized_term"])
    op.create_index("ix_definition_entries_status", "definition_entries", ["status"])
    op.create_index("ix_definition_entries_authority_class", "definition_entries", ["authority_class"])
    op.create_index("ix_definition_entries_status_authority", "definition_entries", ["status", "authority_class"])

    op.create_table(
        "writing_runs",
        sa.Column("mode", sa.String(50), nullable=False),
        sa.Column("status", sa.String(50), nullable=False),
        sa.Column("document_type_key", sa.String(100), nullable=False),
        sa.Column("document_level", sa.String(100), nullable=False),
        sa.Column("authority_config_key", sa.String(150), nullable=False),
        sa.Column("input_json", JSONB, nullable=False),
        sa.Column("research_plan_json", JSONB, nullable=False),
        sa.Column("research_evidence_json", JSONB, nullable=False),
        sa.Column("writing_plan_json", JSONB, nullable=False),
        sa.Column("output_markdown", sa.Text(), nullable=True),
        sa.Column("patches_json", JSONB, nullable=False),
        sa.Column("validation_run_id", UUID, nullable=True),
        sa.Column("result_json", JSONB, nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("id", UUID, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["validation_run_id"], ["rule_runs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_writing_runs_mode", "writing_runs", ["mode"])
    op.create_index("ix_writing_runs_status", "writing_runs", ["status"])
    op.create_index("ix_writing_runs_document_type_key", "writing_runs", ["document_type_key"])
    op.create_index("ix_writing_runs_document_level", "writing_runs", ["document_level"])


def downgrade() -> None:
    op.drop_table("writing_runs")
    op.drop_table("definition_entries")
    op.drop_table("knowledge_source_relationships")
    op.drop_table("knowledge_chunks")
    op.drop_table("knowledge_sources")
    op.execute("DROP EXTENSION IF EXISTS vector")
