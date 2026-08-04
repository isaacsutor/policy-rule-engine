from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class DocumentSection(BaseModel):
    id: str = Field(min_length=1)
    section_type_key: str = Field(min_length=1)
    title: str
    body: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class DocumentContent(BaseModel):
    sections: list[DocumentSection] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    def section_type_keys(self) -> set[str]:
        return {section.section_type_key for section in self.sections}


class DocumentCreate(BaseModel):
    title: str
    document_type_key: str
    document_level: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    initial_content: DocumentContent
    created_by: str | None = None


class DocumentRevisionCreate(BaseModel):
    content: DocumentContent
    change_summary: str | None = None
    created_by: str | None = None


class DocumentRevisionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    document_id: UUID
    revision_number: int
    content_json: dict[str, Any]
    change_summary: str | None
    created_by: str | None


class DocumentRead(BaseModel):
    id: UUID
    title: str
    document_type_key: str
    document_level: str
    metadata: dict[str, Any]
    latest_revision: DocumentRevisionRead | None
