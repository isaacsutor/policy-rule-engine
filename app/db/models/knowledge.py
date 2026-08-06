from datetime import date
from uuid import UUID

from sqlalchemy import (
    Computed,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import vector_column_type


class KnowledgeSource(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "knowledge_sources"
    __table_args__ = (
        UniqueConstraint(
            "collection_key", "source_key", "version", name="uq_knowledge_source_version"
        ),
        Index("ix_knowledge_sources_status_authority", "status", "authority_class"),
    )

    collection_key: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    source_key: Mapped[str] = mapped_column(String(250), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(80), nullable=False, default="1")
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    source_kind: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    authority_class: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="active", index=True)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expiration_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    raw_format: Mapped[str] = mapped_column(String(50), nullable=False, default="markdown")
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    supersedes_source_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("knowledge_sources.id"), nullable=True
    )

    chunks: Mapped[list["KnowledgeChunk"]] = relationship(
        back_populates="source", cascade="all, delete-orphan", order_by="KnowledgeChunk.ordinal"
    )
    definitions: Mapped[list["DefinitionEntry"]] = relationship(
        back_populates="source", cascade="all, delete-orphan"
    )
    supersedes: Mapped["KnowledgeSource | None"] = relationship(remote_side="KnowledgeSource.id")


class KnowledgeChunk(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        UniqueConstraint("source_id", "chunk_key", name="uq_knowledge_chunk_key"),
        Index("ix_knowledge_chunks_source_ordinal", "source_id", "ordinal"),
        Index("ix_knowledge_chunks_search_vector", "search_vector", postgresql_using="gin"),
        Index(
            "ix_knowledge_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    source_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("knowledge_sources.id", ondelete="CASCADE"), nullable=False
    )
    chunk_key: Mapped[str] = mapped_column(String(250), nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    heading_path_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    location_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    search_vector: Mapped[object] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(text, ''))", persisted=True),
        nullable=False,
    )
    embedding: Mapped[object | None] = mapped_column(vector_column_type(768), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(150), nullable=True)

    source: Mapped[KnowledgeSource] = relationship(back_populates="chunks")
    definitions: Mapped[list["DefinitionEntry"]] = relationship(back_populates="chunk")


class KnowledgeSourceRelationship(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "knowledge_source_relationships"
    __table_args__ = (
        UniqueConstraint(
            "source_id", "related_source_id", "relationship_type", name="uq_source_relationship"
        ),
    )

    source_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("knowledge_sources.id", ondelete="CASCADE"), nullable=False
    )
    related_source_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("knowledge_sources.id", ondelete="CASCADE"), nullable=False
    )
    relationship_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class DefinitionEntry(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "definition_entries"
    __table_args__ = (
        Index("ix_definition_entries_normalized_term", "normalized_term"),
        Index("ix_definition_entries_status_authority", "status", "authority_class"),
    )

    term: Mapped[str] = mapped_column(String(300), nullable=False)
    normalized_term: Mapped[str] = mapped_column(String(300), nullable=False)
    aliases_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    definition: Mapped[str] = mapped_column(Text, nullable=False)
    source_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("knowledge_sources.id", ondelete="CASCADE"), nullable=False
    )
    chunk_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("knowledge_chunks.id", ondelete="SET NULL"), nullable=True
    )
    authority_class: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="active", index=True)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    source: Mapped[KnowledgeSource] = relationship(back_populates="definitions")
    chunk: Mapped[KnowledgeChunk | None] = relationship(back_populates="definitions")
