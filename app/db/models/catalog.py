from sqlalchemy import String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class DocumentType(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "document_types"

    key: Mapped[str] = mapped_column(String(100), nullable=False, unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    default_authority_config_key: Mapped[str] = mapped_column(
        String(150), nullable=False, default="enterprise-policy-v1"
    )

    rule_applicability: Mapped[list["RuleApplicability"]] = relationship(
        back_populates="document_type", cascade="all, delete-orphan"
    )
    documents: Mapped[list["Document"]] = relationship(back_populates="document_type")


class SectionType(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "section_types"

    key: Mapped[str] = mapped_column(String(100), nullable=False, unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    heading_aliases_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)

    rule_applicability: Mapped[list["RuleApplicability"]] = relationship(
        back_populates="section_type"
    )
