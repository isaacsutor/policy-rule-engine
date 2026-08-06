from uuid import UUID

from sqlalchemy import Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class RuleRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "rule_runs"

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
    document_type_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("document_types.id"), nullable=False, index=True
    )
    document_level: Mapped[str] = mapped_column(String(100), nullable=False)
    run_mode: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    target_selectors: Mapped[list] = mapped_column(
        "target_section_ids", JSONB, nullable=False, default=list
    )
    input_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    rule_snapshot: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    summary_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    authority_config_key: Mapped[str] = mapped_column(String(150), nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    draft: Mapped["Document | None"] = relationship(back_populates="checklist_runs")
    document_revision: Mapped["DocumentRevision | None"] = relationship(
        back_populates="checklist_runs"
    )
    document_type: Mapped["DocumentType"] = relationship()
    results: Mapped[list["RuleResult"]] = relationship(
        back_populates="rule_run", cascade="all, delete-orphan"
    )


class RuleResult(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "rule_results"

    rule_run_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("rule_runs.id", ondelete="CASCADE"), nullable=False
    )
    business_rule_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("business_rules.id"), nullable=False
    )
    rule_key: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    rule_version: Mapped[str] = mapped_column(String(50), nullable=False)
    rule_name: Mapped[str] = mapped_column(String(250), nullable=False)
    category: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    blocking: Mapped[bool] = mapped_column(nullable=False, default=False)
    target_scope: Mapped[str] = mapped_column(String(30), nullable=False)
    target_id: Mapped[str | None] = mapped_column(String(250), nullable=True, index=True)
    section_id: Mapped[str | None] = mapped_column(String(250), nullable=True, index=True)
    section_type_key: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    section_heading: Mapped[str | None] = mapped_column(String(500), nullable=True)
    section_path_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    section_start_line: Mapped[int | None] = mapped_column(Integer, nullable=True)
    section_end_line: Mapped[int | None] = mapped_column(Integer, nullable=True)
    evaluation_status: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    disposition: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(30), nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    suggested_actions_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    evaluator_metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)

    rule_run: Mapped[RuleRun] = relationship(back_populates="results")
    business_rule: Mapped["BusinessRule"] = relationship(back_populates="results")
