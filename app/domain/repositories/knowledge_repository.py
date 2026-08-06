from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import String, and_, cast, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    DefinitionEntry,
    KnowledgeChunk,
    KnowledgeSource,
    KnowledgeSourceRelationship,
)
from app.db.types import vector_column_type
from app.domain.schemas.knowledge import SearchFilters
from app.domain.services.knowledge_ingestion import normalize_term, vector_literal


@dataclass(frozen=True, slots=True)
class SearchCandidate:
    source_id: UUID
    chunk_id: UUID
    source_key: str
    source_version: str
    title: str
    source_kind: str
    authority_class: str
    status: str
    heading_path: list[str]
    location: dict
    text: str
    metadata: dict
    score: float


class KnowledgeRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @staticmethod
    def _filters(filters: SearchFilters) -> list:
        clauses: list = []
        if filters.collection_keys:
            clauses.append(KnowledgeSource.collection_key.in_(filters.collection_keys))
        if filters.source_ids:
            clauses.append(KnowledgeSource.id.in_(filters.source_ids))
        if filters.source_kinds:
            clauses.append(KnowledgeSource.source_kind.in_(filters.source_kinds))
        if filters.authority_classes:
            clauses.append(KnowledgeSource.authority_class.in_(filters.authority_classes))
        if filters.statuses:
            clauses.append(KnowledgeSource.status.in_(filters.statuses))
        if not filters.include_superseded:
            clauses.append(KnowledgeSource.status != "superseded")
        if filters.effective_on:
            clauses.extend(
                [
                    or_(
                        KnowledgeSource.effective_date.is_(None),
                        KnowledgeSource.effective_date <= filters.effective_on,
                    ),
                    or_(
                        KnowledgeSource.expiration_date.is_(None),
                        KnowledgeSource.expiration_date >= filters.effective_on,
                    ),
                ]
            )
        return clauses

    @staticmethod
    def _candidate(row: tuple, score: float) -> SearchCandidate:
        chunk, source = row[0], row[1]
        return SearchCandidate(
            source_id=source.id,
            chunk_id=chunk.id,
            source_key=source.source_key,
            source_version=source.version,
            title=source.title,
            source_kind=source.source_kind,
            authority_class=source.authority_class,
            status=source.status,
            heading_path=chunk.heading_path_json or [],
            location=chunk.location_json or {},
            text=chunk.text,
            metadata={**(source.metadata_json or {}), **(chunk.metadata_json or {})},
            score=float(score or 0),
        )

    async def lexical_search(
        self,
        *,
        query: str,
        filters: SearchFilters,
        limit: int,
    ) -> list[SearchCandidate]:
        ts_query = func.websearch_to_tsquery("english", query)
        rank = func.ts_rank_cd(KnowledgeChunk.search_vector, ts_query)
        statement = (
            select(KnowledgeChunk, KnowledgeSource, rank.label("score"))
            .join(KnowledgeSource, KnowledgeSource.id == KnowledgeChunk.source_id)
            .where(KnowledgeChunk.search_vector.op("@@")(ts_query), *self._filters(filters))
            .order_by(rank.desc(), KnowledgeSource.title, KnowledgeChunk.ordinal)
            .limit(limit)
        )
        rows = (await self.session.execute(statement)).all()
        if not rows:
            terms = [part for part in query.split() if len(part) > 2][:6]
            if terms:
                ilike_clause = or_(
                    *[
                        or_(
                            KnowledgeChunk.text.ilike(f"%{term}%"),
                            KnowledgeSource.title.ilike(f"%{term}%"),
                        )
                        for term in terms
                    ]
                )
                fallback = (
                    select(KnowledgeChunk, KnowledgeSource, literal(0.01).label("score"))
                    .join(KnowledgeSource, KnowledgeSource.id == KnowledgeChunk.source_id)
                    .where(ilike_clause, *self._filters(filters))
                    .order_by(KnowledgeSource.title, KnowledgeChunk.ordinal)
                    .limit(limit)
                )
                rows = (await self.session.execute(fallback)).all()
        return [self._candidate(row, row.score) for row in rows]

    async def semantic_search(
        self,
        *,
        embedding: list[float],
        filters: SearchFilters,
        limit: int,
        dimensions: int = 768,
    ) -> list[SearchCandidate]:
        vector = vector_literal(embedding)
        assert vector is not None
        distance = KnowledgeChunk.embedding.op("<=>")(
            cast(literal(vector), vector_column_type(dimensions))
        )
        score = 1.0 - distance
        statement = (
            select(KnowledgeChunk, KnowledgeSource, score.label("score"))
            .join(KnowledgeSource, KnowledgeSource.id == KnowledgeChunk.source_id)
            .where(KnowledgeChunk.embedding.is_not(None), *self._filters(filters))
            .order_by(distance.asc())
            .limit(limit)
        )
        rows = (await self.session.execute(statement)).all()
        return [self._candidate(row, row.score) for row in rows]

    async def get_chunks_by_source_ids(
        self,
        source_ids: list[UUID],
        *,
        limit: int = 200,
    ) -> list[SearchCandidate]:
        if not source_ids:
            return []
        statement = (
            select(KnowledgeChunk, KnowledgeSource, literal(1.0).label("score"))
            .join(KnowledgeSource, KnowledgeSource.id == KnowledgeChunk.source_id)
            .where(KnowledgeSource.id.in_(source_ids))
            .order_by(KnowledgeSource.title, KnowledgeChunk.ordinal)
            .limit(limit)
        )
        rows = (await self.session.execute(statement)).all()
        return [self._candidate(row, row.score) for row in rows]

    async def get_chunk(self, chunk_id: UUID) -> SearchCandidate | None:
        statement = (
            select(KnowledgeChunk, KnowledgeSource, literal(1.0).label("score"))
            .join(KnowledgeSource, KnowledgeSource.id == KnowledgeChunk.source_id)
            .where(KnowledgeChunk.id == chunk_id)
        )
        row = (await self.session.execute(statement)).first()
        return self._candidate(row, 1.0) if row else None

    async def related_source_ids(self, source_ids: list[UUID]) -> dict[UUID, set[UUID]]:
        if not source_ids:
            return {}
        statement = select(
            KnowledgeSourceRelationship.source_id,
            KnowledgeSourceRelationship.related_source_id,
        ).where(
            or_(
                KnowledgeSourceRelationship.source_id.in_(source_ids),
                KnowledgeSourceRelationship.related_source_id.in_(source_ids),
            )
        )
        rows = (await self.session.execute(statement)).all()
        result: dict[UUID, set[UUID]] = {source_id: set() for source_id in source_ids}
        for source_id, related_id in rows:
            if source_id in result:
                result[source_id].add(related_id)
            if related_id in result:
                result[related_id].add(source_id)
        return result

    async def related_sources(self, source_id: UUID) -> list[tuple]:
        relationship = KnowledgeSourceRelationship
        related = KnowledgeSource
        outgoing = (
            select(relationship, related, literal("outgoing").label("direction"))
            .join(related, related.id == relationship.related_source_id)
            .where(relationship.source_id == source_id)
        )
        incoming = (
            select(relationship, related, literal("incoming").label("direction"))
            .join(related, related.id == relationship.source_id)
            .where(relationship.related_source_id == source_id)
        )
        rows = list((await self.session.execute(outgoing)).all())
        rows.extend((await self.session.execute(incoming)).all())
        rows.sort(key=lambda row: (row[0].relationship_type, row[1].title.casefold(), row[2]))
        return rows

    async def get_sources(self, source_ids: list[UUID]) -> list[KnowledgeSource]:
        if not source_ids:
            return []
        statement = select(KnowledgeSource).where(KnowledgeSource.id.in_(source_ids))
        return list((await self.session.scalars(statement)).all())

    async def search_definitions(
        self,
        *,
        query: str,
        collection_keys: list[str],
        source_ids: list[UUID],
        exact_term: bool,
        limit: int,
        effective_on: date | None = None,
    ) -> list[tuple[DefinitionEntry, KnowledgeSource]]:
        normalized = normalize_term(query)
        condition = (
            DefinitionEntry.normalized_term == normalized
            if exact_term
            else or_(
                DefinitionEntry.normalized_term.ilike(f"%{normalized}%"),
                DefinitionEntry.term.ilike(f"%{query}%"),
                DefinitionEntry.definition.ilike(f"%{query}%"),
                cast(DefinitionEntry.aliases_json, String).ilike(f"%{query}%"),
            )
        )
        clauses = [condition, DefinitionEntry.status == "active", KnowledgeSource.status == "active"]
        if collection_keys:
            clauses.append(KnowledgeSource.collection_key.in_(collection_keys))
        if source_ids:
            clauses.append(KnowledgeSource.id.in_(source_ids))
        if effective_on:
            clauses.extend(
                [
                    or_(DefinitionEntry.effective_date.is_(None), DefinitionEntry.effective_date <= effective_on),
                    or_(KnowledgeSource.expiration_date.is_(None), KnowledgeSource.expiration_date >= effective_on),
                ]
            )
        statement = (
            select(DefinitionEntry, KnowledgeSource)
            .join(KnowledgeSource, KnowledgeSource.id == DefinitionEntry.source_id)
            .where(and_(*clauses))
            .order_by(DefinitionEntry.normalized_term, KnowledgeSource.title)
            .limit(limit)
        )
        return list((await self.session.execute(statement)).all())
