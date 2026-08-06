from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import (
    Document,
    DocumentRevision,
    DraftKnowledgeSource,
    DraftMaterial,
    RuleRun,
)


@dataclass(slots=True)
class DraftRecord:
    draft: Document
    revision: DocumentRevision
    source_registrations: list[DraftKnowledgeSource]
    materials: list[DraftMaterial]

    @property
    def source_ids(self) -> list[UUID]:
        rows = sorted(
            (item for item in self.source_registrations if item.enabled),
            key=lambda item: (-item.priority, str(item.knowledge_source_id)),
        )
        return [item.knowledge_source_id for item in rows]


class DraftRepository:
    """Loads the complete database-owned context for a draft action."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(
        self,
        draft_id: UUID,
        *,
        revision_id: UUID | None = None,
    ) -> DraftRecord | None:
        statement = (
            select(Document)
            .options(
                selectinload(Document.document_type),
                selectinload(Document.revisions),
                selectinload(Document.source_registrations).selectinload(
                    DraftKnowledgeSource.source
                ),
                selectinload(Document.materials),
            )
            .where(Document.id == draft_id)
        )
        draft = await self.session.scalar(statement)
        if draft is None:
            return None
        revisions = sorted(draft.revisions, key=lambda item: item.revision_number)
        if not revisions:
            return None
        if revision_id is None:
            revision = revisions[-1]
        else:
            revision = next((item for item in revisions if item.id == revision_id), None)
            if revision is None:
                return None
        materials = [item for item in draft.materials if item.status == "active"]
        return DraftRecord(
            draft=draft,
            revision=revision,
            source_registrations=list(draft.source_registrations),
            materials=materials,
        )

    async def latest_completed_checklist_run(self, draft_id: UUID) -> RuleRun | None:
        statement = (
            select(RuleRun)
            .where(RuleRun.document_id == draft_id, RuleRun.status == "completed")
            .order_by(RuleRun.created_at.desc())
            .limit(1)
        )
        return await self.session.scalar(statement)
