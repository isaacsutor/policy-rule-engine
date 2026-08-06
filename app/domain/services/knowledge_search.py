from __future__ import annotations

from collections import defaultdict
from datetime import date
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authority import get_authority_config, resolve_authority_config_key
from app.core.config import Settings
from app.domain.embeddings import EmbeddingProvider
from app.domain.repositories.knowledge_repository import KnowledgeRepository, SearchCandidate
from app.domain.schemas.knowledge import (
    DefinitionCandidate,
    DefinitionSearchRequest,
    DefinitionSearchResponse,
    KnowledgeSearchHit,
    KnowledgeSearchRequest,
    KnowledgeSearchResponse,
)


class KnowledgeSearchService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        embedding_provider: EmbeddingProvider,
    ) -> None:
        self.repository = KnowledgeRepository(session)
        self.settings = settings
        self.embedding_provider = embedding_provider

    def _authority(self, document_type_key: str, document_level: str):
        key = resolve_authority_config_key(
            document_type_key=document_type_key,
            document_level=document_level,
            default_key=self.settings.authority_config_key,
        )
        return key, get_authority_config(key)

    async def search(self, request: KnowledgeSearchRequest) -> KnowledgeSearchResponse:
        authority_key, authority = self._authority(
            request.document_type_key, request.document_level
        )
        pool_size = max(request.max_results * 5, 30)
        lexical = await self.repository.lexical_search(
            query=request.query,
            filters=request.filters,
            limit=pool_size,
        )
        warnings: list[str] = []
        semantic: list[SearchCandidate] = []
        if request.use_semantic:
            try:
                query_embedding = await self.embedding_provider.embed_query(request.query)
                if query_embedding is not None:
                    semantic = await self.repository.semantic_search(
                        embedding=query_embedding,
                        filters=request.filters,
                        limit=pool_size,
                        dimensions=self.settings.knowledge_embedding_dimensions,
                    )
                else:
                    warnings.append("Semantic search is disabled; lexical search was used.")
            except Exception as exc:
                warnings.append(f"Semantic search failed; lexical search was used: {exc}")

        # Ensure explicitly selected sources remain available even if the query is weak.
        selected = await self.repository.get_chunks_by_source_ids(
            request.filters.source_ids,
            limit=pool_size,
        )
        by_key: dict[UUID, SearchCandidate] = {}
        lexical_rank: dict[UUID, int] = {}
        semantic_rank: dict[UUID, int] = {}
        for rank, item in enumerate(lexical, 1):
            by_key[item.chunk_id] = item
            lexical_rank[item.chunk_id] = rank
        for rank, item in enumerate(semantic, 1):
            by_key.setdefault(item.chunk_id, item)
            semantic_rank[item.chunk_id] = rank
        for item in selected:
            by_key.setdefault(item.chunk_id, item)

        related_ids: set[UUID] = set()
        if request.include_related_sources and request.filters.source_ids:
            relation_map = await self.repository.related_source_ids(request.filters.source_ids)
            for values in relation_map.values():
                related_ids.update(values)

        precedence = {name: rank for rank, name in enumerate(authority.precedence)}
        lexical_weight = request.lexical_weight if request.lexical_weight is not None else self.settings.knowledge_lexical_weight
        semantic_weight = request.semantic_weight if request.semantic_weight is not None else self.settings.knowledge_semantic_weight
        authority_weight = request.authority_weight if request.authority_weight is not None else self.settings.knowledge_authority_weight
        rrf_k = self.settings.knowledge_rrf_k
        hits: list[KnowledgeSearchHit] = []
        for chunk_id, item in by_key.items():
            authority_rank = precedence.get(item.authority_class, len(precedence) + 5)
            authority_score = 1.0 / (authority_rank + 1)
            lexical_score = (
                1.0 / (rrf_k + lexical_rank[chunk_id]) if chunk_id in lexical_rank else 0.0
            )
            semantic_score = (
                1.0 / (rrf_k + semantic_rank[chunk_id]) if chunk_id in semantic_rank else 0.0
            )
            relationship_boost = 0.03 if item.source_id in related_ids else 0.0
            selected_boost = 0.05 if item.source_id in request.filters.source_ids else 0.0
            combined = (
                lexical_weight * lexical_score
                + semantic_weight * semantic_score
                + authority_weight * authority_score
                + relationship_boost
                + selected_boost
            )
            hits.append(
                KnowledgeSearchHit(
                    source_id=item.source_id,
                    chunk_id=item.chunk_id,
                    source_key=item.source_key,
                    source_version=item.source_version,
                    title=item.title,
                    source_kind=item.source_kind,
                    authority_class=item.authority_class,
                    authority_rank=authority_rank,
                    status=item.status,
                    heading_path=item.heading_path,
                    location=item.location,
                    text=item.text,
                    lexical_score=lexical_score,
                    semantic_score=semantic_score,
                    authority_score=authority_score,
                    relationship_boost=relationship_boost,
                    combined_score=combined,
                    metadata=item.metadata,
                )
            )
        hits.sort(
            key=lambda hit: (
                -hit.combined_score,
                hit.authority_rank,
                hit.title.casefold(),
                str(hit.chunk_id),
            )
        )
        return KnowledgeSearchResponse(
            query=request.query,
            authority_config_key=authority_key,
            hits=hits[: request.max_results],
            warnings=warnings,
            metadata={
                "lexical_candidate_count": len(lexical),
                "semantic_candidate_count": len(semantic),
                "fusion": "rrf_plus_authority_v1",
            },
        )

    async def definitions(
        self,
        request: DefinitionSearchRequest,
    ) -> DefinitionSearchResponse:
        authority_key, authority = self._authority(
            request.document_type_key, request.document_level
        )
        rows = await self.repository.search_definitions(
            query=request.query,
            collection_keys=request.collection_keys,
            source_ids=request.source_ids,
            exact_term=request.exact_term,
            limit=max(request.max_results * 3, 20),
            effective_on=date.today(),
        )
        precedence = {name: rank for rank, name in enumerate(authority.precedence)}
        grouped: dict[str, list[tuple]] = defaultdict(list)
        for definition, source in rows:
            grouped[definition.normalized_term].append((definition, source))

        candidates: list[DefinitionCandidate] = []
        has_conflicts = False
        for normalized_term, entries in grouped.items():
            entries.sort(
                key=lambda row: (
                    precedence.get(row[0].authority_class, len(precedence) + 5),
                    -(row[0].effective_date.toordinal() if row[0].effective_date else 0),
                    row[1].title.casefold(),
                )
            )
            distinct = {" ".join(row[0].definition.casefold().split()) for row in entries}
            conflicting = len(distinct) > 1
            has_conflicts = has_conflicts or conflicting
            conflict_group = normalized_term if conflicting else None
            for index, (definition, source) in enumerate(entries):
                candidates.append(
                    DefinitionCandidate(
                        id=definition.id,
                        term=definition.term,
                        normalized_term=definition.normalized_term,
                        aliases=definition.aliases_json or [],
                        definition=definition.definition,
                        source_id=source.id,
                        source_key=source.source_key,
                        source_version=source.version,
                        source_title=source.title,
                        chunk_id=definition.chunk_id,
                        authority_class=definition.authority_class,
                        authority_rank=precedence.get(
                            definition.authority_class, len(precedence) + 5
                        ),
                        status=definition.status,
                        effective_date=definition.effective_date,
                        preferred=index == 0,
                        conflict_group=conflict_group,
                        metadata=definition.metadata_json or {},
                    )
                )
        candidates.sort(
            key=lambda item: (
                item.normalized_term,
                not item.preferred,
                item.authority_rank,
                item.source_title.casefold(),
            )
        )
        if not request.include_conflicting:
            candidates = [item for item in candidates if item.preferred]
        return DefinitionSearchResponse(
            query=request.query,
            authority_config_key=authority_key,
            candidates=candidates[: request.max_results],
            has_conflicts=has_conflicts,
            warnings=(
                ["Conflicting authoritative definitions were found and must be resolved."]
                if has_conflicts
                else []
            ),
        )
