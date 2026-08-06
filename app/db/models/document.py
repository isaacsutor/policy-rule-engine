from uuid import UUID

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Document(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Database aggregate exposed by the API as a draft.

    A draft owns its classification, revisions, registered grounding sources, and
    persistent working materials. Operational endpoints receive only this ID and
    action-specific inputs; the backend hydrates the remaining context.
    """

    __tablename__ = "documents"

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    document_type_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("document_types.id"), nullable=False, index=True
    )
    document_level: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    document_type: Mapped["DocumentType"] = relationship(back_populates="documents")
    revisions: Mapped[list["DocumentRevision"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="DocumentRevision.revision_number",
    )
    source_registrations: Mapped[list["DraftKnowledgeSource"]] = relationship(
        back_populates="draft", cascade="all, delete-orphan"
    )
    materials: Mapped[list["DraftMaterial"]] = relationship(
        back_populates="draft", cascade="all, delete-orphan"
    )
    checklist_runs: Mapped[list["RuleRun"]] = relationship(back_populates="draft")
    writing_runs: Mapped[list["WritingRun"]] = relationship(back_populates="draft")
    assistance_runs: Mapped[list["AssistanceRun"]] = relationship(back_populates="draft")


class DocumentRevision(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable Markdown snapshot belonging to a draft."""

    __tablename__ = "document_revisions"
    __table_args__ = (
        UniqueConstraint("document_id", "revision_number", name="uq_document_revision_number"),
    )

    document_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    raw_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
    parsed_content_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    content_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    change_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(250), nullable=True)

    document: Mapped[Document] = relationship(back_populates="revisions")
    checklist_runs: Mapped[list["RuleRun"]] = relationship(back_populates="document_revision")
    writing_runs: Mapped[list["WritingRun"]] = relationship(back_populates="document_revision")
    assistance_runs: Mapped[list["AssistanceRun"]] = relationship(
        back_populates="document_revision"
    )


class DraftKnowledgeSource(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Registers a repository source as grounding context for a draft."""

    __tablename__ = "draft_knowledge_sources"
    __table_args__ = (
        UniqueConstraint("document_id", "knowledge_source_id", name="uq_draft_knowledge_source"),
    )

    document_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False,
        index=True,
    )
    knowledge_source_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("knowledge_sources.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[str] = mapped_column(String(80), nullable=False, default="grounding")
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    include_related_sources: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    draft: Mapped[Document] = relationship(back_populates="source_registrations")
    source: Mapped["KnowledgeSource"] = relationship()


class DraftMaterial(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Persistent draft-specific notes, requirements, brain dumps, or uploads.

    These records replace repeatedly sending transient materials to every writer,
    remediation, or autocomplete request.
    """

    __tablename__ = "draft_materials"

    document_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    raw_format: Mapped[str] = mapped_column(String(50), nullable=False, default="markdown")
    material_kind: Mapped[str] = mapped_column(String(80), nullable=False, default="reference")
    authority_class: Mapped[str] = mapped_column(
        String(120), nullable=False, default="user_provided_material"
    )
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="active", index=True)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    draft: Mapped[Document] = relationship(back_populates="materials")
