from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authority import AuthorityConfig, get_authority_config, resolve_authority_config_key
from app.db.models import Document, DocumentRevision, DraftKnowledgeSource, DraftMaterial
from app.domain.repositories.draft_repository import DraftRepository
from app.domain.schemas.document import DocumentContent
from app.domain.schemas.knowledge import TransientMaterial
from app.domain.services.document_parser import parse_document_markdown


@dataclass(slots=True)
class DraftExecutionContext:
    """Hydrated backend context used by checklist and authoring services."""

    draft: Document
    revision: DocumentRevision
    document: DocumentContent
    authority_config_key: str
    authority_config: AuthorityConfig
    source_registrations: list[DraftKnowledgeSource]
    source_ids: list[UUID]
    materials: list[TransientMaterial]

    @property
    def document_type_key(self) -> str:
        return self.draft.document_type.key

    @property
    def document_level(self) -> str:
        return self.draft.document_level


class DraftContextService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = DraftRepository(session)

    async def load(
        self,
        draft_id: UUID,
        *,
        revision_id: UUID | None = None,
    ) -> DraftExecutionContext:
        record = await self.repository.get(draft_id, revision_id=revision_id)
        if record is None:
            raise ValueError("Draft or requested draft revision not found")
        markdown = record.revision.raw_markdown or ""
        document = await parse_document_markdown(
            self.session,
            markdown,
            metadata=record.draft.metadata_json,
        )
        authority_key = resolve_authority_config_key(
            document_type_key=record.draft.document_type.key,
            document_level=record.draft.document_level,
            default_key=record.draft.document_type.default_authority_config_key,
        )
        materials = [
            TransientMaterial(
                material_id=str(item.id),
                title=item.title,
                content=item.content,
                raw_format=item.raw_format,
                material_kind=item.material_kind,
                authority_class=item.authority_class,
                metadata=item.metadata_json or {},
            )
            for item in record.materials
        ]
        return DraftExecutionContext(
            draft=record.draft,
            revision=record.revision,
            document=document,
            authority_config_key=authority_key,
            authority_config=get_authority_config(authority_key),
            source_registrations=record.source_registrations,
            source_ids=record.source_ids,
            materials=materials,
        )
