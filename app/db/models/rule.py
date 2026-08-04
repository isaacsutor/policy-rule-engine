from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class BusinessRule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "business_rules"
    __table_args__ = (
        UniqueConstraint("rule_key", "version", name="uq_business_rules_key_version"),
    )

    rule_key: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(250), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(30), nullable=False)
    blocking: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    evaluator_key: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    definition_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)

    applicability: Mapped[list["RuleApplicability"]] = relationship(
        back_populates="business_rule", cascade="all, delete-orphan"
    )
    results: Mapped[list["RuleResult"]] = relationship(back_populates="business_rule")


class RuleApplicability(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "rule_applicability"
    __table_args__ = (
        CheckConstraint(
            "(target_scope = 'document' AND section_type_id IS NULL) OR "
            "(target_scope = 'section' AND section_type_id IS NOT NULL)",
            name="valid_scope_section_pair",
        ),
        Index(
            "uq_rule_applicability_document_scope",
            "business_rule_id",
            "document_type_id",
            unique=True,
            postgresql_where=text("section_type_id IS NULL"),
        ),
        Index(
            "uq_rule_applicability_section_scope",
            "business_rule_id",
            "document_type_id",
            "section_type_id",
            unique=True,
            postgresql_where=text("section_type_id IS NOT NULL"),
        ),
        Index("ix_rule_applicability_lookup", "document_type_id", "section_type_id"),
    )

    business_rule_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("business_rules.id", ondelete="CASCADE"),
        nullable=False,
    )
    document_type_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("document_types.id", ondelete="CASCADE"),
        nullable=False,
    )
    section_type_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("section_types.id", ondelete="CASCADE"),
        nullable=True,
    )
    target_scope: Mapped[str] = mapped_column(String(30), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    conditions_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    business_rule: Mapped[BusinessRule] = relationship(back_populates="applicability")
    document_type: Mapped["DocumentType"] = relationship(back_populates="rule_applicability")
    section_type: Mapped["SectionType | None"] = relationship(back_populates="rule_applicability")
