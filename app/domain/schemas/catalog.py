from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class DocumentTypeCreate(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_\-]*$")
    display_name: str
    description: str | None = None
    default_authority_config_key: str = "enterprise-policy-v1"


class DocumentTypeRead(DocumentTypeCreate):
    model_config = ConfigDict(from_attributes=True)
    id: UUID


class SectionTypeCreate(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_\-]*$")
    display_name: str
    description: str | None = None
    heading_aliases: list[str] = Field(default_factory=list)


class SectionTypeRead(SectionTypeCreate):
    id: UUID
