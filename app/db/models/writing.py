from uuid import UUID

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class WritingRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "writing_runs"

    document_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True,
        index=True,
    )
    document_revision_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("document_revisions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    mode: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    document_type_key: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    document_level: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    authority_config_key: Mapped[str] = mapped_column(String(150), nullable=False)
    input_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    research_plan_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    research_evidence_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    writing_plan_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    output_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
    patches_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    validation_run_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("rule_runs.id", ondelete="SET NULL"), nullable=True
    )
    result_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    draft: Mapped["Document | None"] = relationship(back_populates="writing_runs")
    document_revision: Mapped["DocumentRevision | None"] = relationship(
        back_populates="writing_runs"
    )
    validation_run: Mapped["RuleRun | None"] = relationship()
