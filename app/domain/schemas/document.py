import re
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
    markdown: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    def section_type_keys(self) -> set[str]:
        if self.sections:
            return {section.section_type_key for section in self.sections}
        return {section.section_type_key for section in self.markdown_sections()}

    def sections_or_markdown_sections(self) -> list[DocumentSection]:
        if self.sections:
            return self.sections
        return self.markdown_sections()

    def markdown_sections(self) -> list[DocumentSection]:
        if self.markdown is None:
            return []

        def normalize_key(text: str) -> str:
            key = text.strip().lower()
            key = re.sub(r"[^a-z0-9\s]+", "", key)
            key = re.sub(r"\s+", "_", key)
            return key or "document"

        sections: list[DocumentSection] = []
        current_title: str | None = None
        current_lines: list[str] = []
        seen_ids: dict[str, int] = {}

        for line in self.markdown.splitlines():
            match = re.match(r"^(#{1,6})\s+(.*\S)\s*$", line)
            if match:
                if current_title is not None or current_lines:
                    body = "\n".join(current_lines).strip()
                    title = current_title or "Document"
                    key = normalize_key(title)
                    section_id = key
                    count = seen_ids.get(section_id, 0)
                    if count:
                        section_id = f"{section_id}-{count+1}"
                    seen_ids[section_id] = count + 1
                    sections.append(
                        DocumentSection(
                            id=section_id,
                            section_type_key=key,
                            title=title,
                            body=body,
                        )
                    )
                current_title = match.group(2).strip()
                current_lines = []
                continue

            if current_title is None:
                current_title = "Document"
            current_lines.append(line)

        if current_title is not None or current_lines:
            body = "\n".join(current_lines).strip()
            title = current_title or "Document"
            key = normalize_key(title)
            section_id = key
            count = seen_ids.get(section_id, 0)
            if count:
                section_id = f"{section_id}-{count+1}"
            sections.append(
                DocumentSection(
                    id=section_id,
                    section_type_key=key,
                    title=title,
                    body=body,
                )
            )

        return sections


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
