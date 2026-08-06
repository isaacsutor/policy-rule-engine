from uuid import UUID

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class AssistanceRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "assistance_runs"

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
    action_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    document_type_key: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    document_level: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    authority_config_key: Mapped[str] = mapped_column(String(150), nullable=False)
    source_rule_run_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("rule_runs.id", ondelete="SET NULL"), nullable=True
    )
    input_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    plan_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    output_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
    patches_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    validation_run_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("rule_runs.id", ondelete="SET NULL"), nullable=True
    )
    result_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    draft: Mapped["Document | None"] = relationship(back_populates="assistance_runs")
    document_revision: Mapped["DocumentRevision | None"] = relationship(
        back_populates="assistance_runs"
    )
    source_rule_run: Mapped["RuleRun | None"] = relationship(
        foreign_keys=[source_rule_run_id]
    )
    validation_run: Mapped["RuleRun | None"] = relationship(
        foreign_keys=[validation_run_id]
    )
