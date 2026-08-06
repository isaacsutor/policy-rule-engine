from __future__ import annotations

import re
from typing import Any
from uuid import UUID

from app.domain.repositories.knowledge_repository import KnowledgeRepository
from app.domain.schemas.knowledge import (
    DefinitionSearchRequest,
    KnowledgeSearchRequest,
    SearchFilters,
)
from app.core.enums import ResearchScope
from app.domain.schemas.writer import WriterRequest
from app.domain.writer.base import WriterExecutionContext

_TOKEN_RE = re.compile(r"[A-Za-z0-9_\-]+")


def _tokens(value: str) -> set[str]:
    return {token.casefold() for token in _TOKEN_RE.findall(value) if len(token) > 2}


class WriterToolset:
    """Invocation-scoped read-only tools for writer research."""

    def __init__(self, request: WriterRequest, context: WriterExecutionContext) -> None:
        self.request = request
        self.context = context
        self.accessed_sources: dict[UUID, dict[str, Any]] = {}
        self.accessed_definitions: dict[UUID, dict[str, Any]] = {}

    @property
    def allowed_tool_names(self) -> set[str]:
        names = {
            "get_prior_document_sections",
            "get_authority_hierarchy",
            "list_applicable_rule_constraints",
        }
        if self.request.research_scope in {
            ResearchScope.KNOWLEDGE_BASE,
            ResearchScope.BOTH,
        }:
            names.update(
                {
                    "search_knowledge_base",
                    "get_seed_source_chunks",
                    "get_source_chunk",
                    "find_related_sources",
                    "search_definitions",
                    "compare_source_authority",
                }
            )
        if self.request.research_scope in {
            ResearchScope.PROVIDED_MATERIALS,
            ResearchScope.BOTH,
        }:
            names.add("search_provided_materials")
        return names

    def _record_hits(self, hits: list[Any]) -> None:
        for hit in hits:
            self.accessed_sources[hit.chunk_id] = hit.model_dump(mode="json")

    def functions(self) -> list:
        request = self.request
        context = self.context
        repository: KnowledgeRepository = context.knowledge_search.repository

        async def search_knowledge_base(
            query: str,
            authority_classes: list[str] | None = None,
            source_kinds: list[str] | None = None,
            collection_keys: list[str] | None = None,
            max_results: int = 8,
        ) -> dict[str, Any]:
            """Search active knowledge-base passages using hybrid retrieval and authority ranking.

            Args:
                query: The precise fact, obligation, topic, or guidance to retrieve.
                authority_classes: Optional authority classes to restrict the search.
                source_kinds: Optional source document kinds to restrict the search.
                collection_keys: Optional knowledge collections to restrict the search.
                max_results: Maximum passages to return, from 1 to 20.
            """
            response = await context.knowledge_search.search(
                KnowledgeSearchRequest(
                    query=query,
                    document_type_key=request.document_type_key,
                    document_level=request.document_level,
                    filters=SearchFilters(
                        collection_keys=collection_keys or [],
                        authority_classes=authority_classes or [],
                        source_kinds=source_kinds or [],
                    ),
                    max_results=max(1, min(max_results, 20)),
                    use_semantic=True,
                    include_related_sources=True,
                )
            )
            self._record_hits(response.hits)
            return response.model_dump(mode="json")

        async def get_seed_source_chunks(max_results: int = 40) -> dict[str, Any]:
            """Retrieve chunks from source documents explicitly supplied by the user."""
            candidates = await repository.get_chunks_by_source_ids(
                request.source_ids,
                limit=max(1, min(max_results, 100)),
            )
            precedence = {
                name: rank for rank, name in enumerate(context.authority_config.precedence)
            }
            results: list[dict[str, Any]] = []
            for candidate in candidates:
                authority_rank = precedence.get(
                    candidate.authority_class,
                    len(precedence) + 5,
                )
                payload = {
                    "source_id": str(candidate.source_id),
                    "chunk_id": str(candidate.chunk_id),
                    "source_key": candidate.source_key,
                    "source_version": candidate.source_version,
                    "title": candidate.title,
                    "source_kind": candidate.source_kind,
                    "authority_class": candidate.authority_class,
                    "authority_rank": authority_rank,
                    "status": candidate.status,
                    "heading_path": candidate.heading_path,
                    "location": candidate.location,
                    "text": candidate.text,
                    "lexical_score": 0.0,
                    "semantic_score": 0.0,
                    "authority_score": 1.0 / (authority_rank + 1),
                    "combined_score": 1.0,
                    "relationship_boost": 0.0,
                    "metadata": candidate.metadata,
                }
                self.accessed_sources[candidate.chunk_id] = payload
                results.append(payload)
            return {"results": results}

        async def get_source_chunk(chunk_id: str) -> dict[str, Any]:
            """Retrieve one exact source passage by chunk UUID."""
            try:
                parsed = UUID(chunk_id)
            except ValueError:
                return {"found": False, "error": "invalid_chunk_id"}
            candidate = await repository.get_chunk(parsed)
            if candidate is None:
                return {"found": False, "chunk_id": chunk_id}
            precedence = {
                name: rank for rank, name in enumerate(context.authority_config.precedence)
            }
            authority_rank = precedence.get(
                candidate.authority_class,
                len(precedence) + 5,
            )
            payload = {
                "source_id": str(candidate.source_id),
                "chunk_id": str(candidate.chunk_id),
                "source_key": candidate.source_key,
                "source_version": candidate.source_version,
                "title": candidate.title,
                "source_kind": candidate.source_kind,
                "authority_class": candidate.authority_class,
                "authority_rank": authority_rank,
                "status": candidate.status,
                "heading_path": candidate.heading_path,
                "location": candidate.location,
                "text": candidate.text,
                "lexical_score": 0.0,
                "semantic_score": 0.0,
                "authority_score": 1.0 / (authority_rank + 1),
                "combined_score": 1.0 / (authority_rank + 1),
                "relationship_boost": 0.0,
                "metadata": candidate.metadata,
            }
            self.accessed_sources[candidate.chunk_id] = payload
            return {"found": True, "chunk": payload}

        async def find_related_sources(source_id: str) -> dict[str, Any]:
            """List documents explicitly related to a source through repository relationships."""
            try:
                parsed = UUID(source_id)
            except ValueError:
                return {"results": [], "error": "invalid_source_id"}
            rows = await repository.related_sources(parsed)
            return {
                "results": [
                    {
                        "source_id": str(source.id),
                        "source_key": source.source_key,
                        "version": source.version,
                        "title": source.title,
                        "authority_class": source.authority_class,
                        "status": source.status,
                        "relationship_type": relationship.relationship_type,
                        "direction": direction,
                        "metadata": relationship.metadata_json or {},
                    }
                    for relationship, source, direction in rows
                ]
            }


        async def compare_source_authority(source_ids: list[str]) -> dict[str, Any]:
            """Compare candidate source documents using the configured authority hierarchy."""
            parsed_ids: list[UUID] = []
            invalid_ids: list[str] = []
            for source_id in source_ids[:50]:
                try:
                    parsed_ids.append(UUID(source_id))
                except ValueError:
                    invalid_ids.append(source_id)
            sources = await repository.get_sources(parsed_ids)
            precedence = {
                name: rank for rank, name in enumerate(context.authority_config.precedence)
            }
            ranked = sorted(
                sources,
                key=lambda source: (
                    source.status != "active",
                    precedence.get(source.authority_class, len(precedence) + 5),
                    -(source.effective_date.toordinal() if source.effective_date else 0),
                    source.title.casefold(),
                ),
            )
            return {
                "authority_config_key": context.authority_config_key,
                "ranked_sources": [
                    {
                        "source_id": str(source.id),
                        "source_key": source.source_key,
                        "version": source.version,
                        "title": source.title,
                        "authority_class": source.authority_class,
                        "authority_rank": precedence.get(
                            source.authority_class, len(precedence) + 5
                        ),
                        "status": source.status,
                        "effective_date": (
                            source.effective_date.isoformat()
                            if source.effective_date
                            else None
                        ),
                        "preferred": index == 0,
                    }
                    for index, source in enumerate(ranked)
                ],
                "invalid_source_ids": invalid_ids,
                "conflict_behavior": context.authority_config.conflict_behavior,
            }

        async def search_definitions(
            query: str,
            exact_term: bool = False,
            collection_keys: list[str] | None = None,
            max_results: int = 10,
        ) -> dict[str, Any]:
            """Search definitions extracted from authoritative definitions and glossaries."""
            response = await context.knowledge_search.definitions(
                DefinitionSearchRequest(
                    query=query,
                    document_type_key=request.document_type_key,
                    document_level=request.document_level,
                    collection_keys=collection_keys or [],
                    exact_term=exact_term,
                    max_results=max(1, min(max_results, 20)),
                    include_conflicting=True,
                )
            )
            for candidate in response.candidates:
                self.accessed_definitions[candidate.id] = candidate.model_dump(mode="json")
            return response.model_dump(mode="json")

        def search_provided_materials(
            query: str,
            material_kinds: list[str] | None = None,
            max_results: int = 8,
        ) -> dict[str, Any]:
            """Search user-provided brain dumps, notes, requirements, and references."""
            query_tokens = _tokens(query)
            allowed = set(material_kinds or [])
            scored: list[tuple[int, str, Any]] = []
            for material in request.materials:
                if allowed and material.material_kind not in allowed:
                    continue
                overlap = len(
                    query_tokens & _tokens(f"{material.title}\n{material.content}")
                )
                scored.append((-overlap, material.material_id, material))
            scored.sort(key=lambda item: item[:2])
            selected = [item[-1] for item in scored[: max(1, min(max_results, 20))]]
            return {
                "results": [
                    {
                        "material_id": item.material_id,
                        "title": item.title,
                        "material_kind": item.material_kind,
                        "authority_class": item.authority_class,
                        "content": item.content[:12000],
                        "metadata": item.metadata,
                    }
                    for item in selected
                ]
            }

        def get_prior_document_sections(
            section_type_key: str | None = None,
            heading_contains: str | None = None,
            max_results: int = 20,
        ) -> dict[str, Any]:
            """List parsed sections from the prior Markdown when revising a document."""
            if context.prior_document is None:
                return {"sections": [], "count": 0}
            sections = context.prior_document.sections
            if section_type_key:
                sections = [
                    section
                    for section in sections
                    if section.section_type_key == section_type_key
                ]
            if heading_contains:
                needle = heading_contains.casefold()
                sections = [section for section in sections if needle in section.heading.casefold()]
            sections = sections[: max(1, min(max_results, 50))]
            return {
                "sections": [section.model_dump(mode="json") for section in sections],
                "count": len(sections),
            }

        def get_authority_hierarchy() -> dict[str, Any]:
            """Return the source authority precedence governing this writing request."""
            authority = context.authority_config
            return {
                "config_key": authority.key,
                "precedence": list(authority.precedence),
                "conflict_behavior": authority.conflict_behavior,
                "missing_authority_behavior": authority.missing_authority_behavior,
            }

        def list_applicable_rule_constraints(
            section_type_key: str | None = None,
        ) -> dict[str, Any]:
            """List applicable authoring constraints, optionally for one section type."""
            rules = context.rule_contract
            if section_type_key:
                rules = [
                    rule
                    for rule in rules
                    if rule.get("section_type_key") in {None, section_type_key}
                ]
            return {"rules": rules[:200]}

        functions = [
            get_prior_document_sections,
            get_authority_hierarchy,
            list_applicable_rule_constraints,
        ]
        if request.research_scope in {
            ResearchScope.KNOWLEDGE_BASE,
            ResearchScope.BOTH,
        }:
            functions.extend(
                [
                    search_knowledge_base,
                    get_seed_source_chunks,
                    get_source_chunk,
                    find_related_sources,
                    search_definitions,
                    compare_source_authority,
                ]
            )
        if request.research_scope in {
            ResearchScope.PROVIDED_MATERIALS,
            ResearchScope.BOTH,
        }:
            functions.append(search_provided_materials)
        return functions
