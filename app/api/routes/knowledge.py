"""Knowledge-repository administration and draft-scoped search endpoints.

Repository ingestion and relationship endpoints are administrative. Operational
search endpoints are nested under a draft ID so the backend can enforce the draft's
registered source set, document hierarchy, and authority configuration.
"""

from uuid import UUID

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select

from app.api.deps import SessionDep
from app.core.config import get_settings
from app.db.models import (
    DefinitionEntry,
    KnowledgeChunk,
    KnowledgeSource,
    KnowledgeSourceRelationship,
)
from app.domain.embeddings import build_embedding_provider
from app.domain.repositories.knowledge_repository import KnowledgeRepository
from app.domain.schemas.knowledge import (
    DefinitionSearchRequest,
    DefinitionSearchResponse,
    DraftDefinitionSearchRequest,
    DraftKnowledgeSearchRequest,
    KnowledgeIngestResponse,
    KnowledgeSearchRequest,
    KnowledgeSearchResponse,
    KnowledgeSourceCreate,
    KnowledgeSourceRead,
    RelatedSourceRead,
    SearchFilters,
    SourceRelationshipCreate,
)
from app.domain.services.draft_context import DraftContextService
from app.domain.services.knowledge_ingestion import KnowledgeIngestionService
from app.domain.services.knowledge_search import KnowledgeSearchService

admin_router = APIRouter(prefix="/knowledge", tags=["knowledge-administration"])
draft_router = APIRouter(prefix="/drafts/{draft_id}/knowledge", tags=["draft-knowledge"])


@admin_router.post(
    "/sources",
    response_model=KnowledgeIngestResponse,
    summary="Ingest a repository source",
    description=(
        "Administrative endpoint that parses, chunks, optionally embeds, and extracts definitions "
        "from an authoritative or supporting source. Register the returned source to one or more "
        "drafts through POST /drafts/{draft_id}/sources."
    ),
)
async def ingest_source(
    payload: KnowledgeSourceCreate,
    session: SessionDep,
) -> KnowledgeIngestResponse:
    """Add a versioned document to the shared knowledge repository."""

    settings = get_settings()
    service = KnowledgeIngestionService(session, build_embedding_provider(settings))
    return await service.ingest(payload)


@admin_router.get(
    "/sources/{source_id}",
    response_model=KnowledgeSourceRead,
    summary="Get a repository source",
    description="Returns source metadata and ingestion counts for repository administration.",
)
async def get_source(source_id: UUID, session: SessionDep) -> KnowledgeSourceRead:
    """Retrieve repository metadata for one source version."""

    source = await session.get(KnowledgeSource, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Knowledge source not found")
    chunk_count = await session.scalar(
        select(func.count())
        .select_from(KnowledgeChunk)
        .where(KnowledgeChunk.source_id == source.id)
    )
    definition_count = await session.scalar(
        select(func.count())
        .select_from(DefinitionEntry)
        .where(DefinitionEntry.source_id == source.id)
    )
    return KnowledgeSourceRead(
        id=source.id,
        collection_key=source.collection_key,
        source_key=source.source_key,
        version=source.version,
        title=source.title,
        source_kind=source.source_kind,
        authority_class=source.authority_class,
        status=source.status,
        effective_date=source.effective_date,
        expiration_date=source.expiration_date,
        checksum=source.checksum,
        metadata=source.metadata_json,
        chunk_count=int(chunk_count or 0),
        definition_count=int(definition_count or 0),
    )


@admin_router.post(
    "/sources/{source_id}/relationships",
    status_code=201,
    summary="Create a source relationship",
    description=(
        "Administrative endpoint for supersedes, implements, references, derived-from, related, "
        "conflict, and parent relationships used by hierarchy-aware retrieval."
    ),
)
async def create_relationship(
    source_id: UUID,
    payload: SourceRelationshipCreate,
    session: SessionDep,
) -> dict[str, str]:
    """Link two repository sources so retrieval can traverse their relationship."""

    if await session.get(KnowledgeSource, source_id) is None:
        raise HTTPException(status_code=404, detail="Source not found")
    if await session.get(KnowledgeSource, payload.related_source_id) is None:
        raise HTTPException(status_code=404, detail="Related source not found")
    relationship = KnowledgeSourceRelationship(
        source_id=source_id,
        related_source_id=payload.related_source_id,
        relationship_type=payload.relationship_type,
        metadata_json=payload.metadata,
    )
    session.add(relationship)
    await session.commit()
    return {"id": str(relationship.id)}


@admin_router.get(
    "/sources/{source_id}/related",
    response_model=list[RelatedSourceRead],
    summary="List related repository sources",
    description="Shows incoming and outgoing source relationships used by grounded research.",
)
async def get_related_sources(
    source_id: UUID,
    session: SessionDep,
) -> list[RelatedSourceRead]:
    """Return both directions of the repository relationship graph."""

    rows = await KnowledgeRepository(session).related_sources(source_id)
    return [
        RelatedSourceRead(
            source_id=source_id,
            direction=direction,
            related_source_id=source.id,
            relationship_type=relationship.relationship_type,
            related_source_key=source.source_key,
            related_title=source.title,
            related_authority_class=source.authority_class,
            metadata=relationship.metadata_json or {},
        )
        for relationship, source, direction in rows
    ]


@draft_router.post(
    "/search",
    response_model=KnowledgeSearchResponse,
    summary="Search knowledge registered to a draft",
    description=(
        "Searches only the enabled repository sources registered to the draft, with optional "
        "related-source expansion. Document type, level, authority hierarchy, and source IDs are "
        "resolved from the database rather than accepted from the client."
    ),
)
async def search_draft_knowledge(
    draft_id: UUID,
    payload: DraftKnowledgeSearchRequest,
    session: SessionDep,
) -> KnowledgeSearchResponse:
    """Run hybrid lexical/vector search within a draft's authorized source context."""

    try:
        context = await DraftContextService(session).load(draft_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    settings = get_settings()
    service = KnowledgeSearchService(session, settings, build_embedding_provider(settings))
    return await service.search(
        KnowledgeSearchRequest(
            query=payload.query,
            document_type_key=context.document_type_key,
            document_level=context.document_level,
            filters=SearchFilters(
                source_ids=context.source_ids,
                source_kinds=payload.source_kinds,
                authority_classes=payload.authority_classes,
            ),
            max_results=payload.max_results,
            use_semantic=payload.use_semantic,
            include_related_sources=payload.include_related_sources,
        )
    )


@draft_router.post(
    "/definitions/search",
    response_model=DefinitionSearchResponse,
    summary="Search definitions available to a draft",
    description=(
        "Searches extracted glossary and definition records from sources registered to the draft, "
        "then ranks conflicting candidates using the draft's authority hierarchy."
    ),
)
async def search_draft_definitions(
    draft_id: UUID,
    payload: DraftDefinitionSearchRequest,
    session: SessionDep,
) -> DefinitionSearchResponse:
    """Suggest authoritative definition candidates for a draft."""

    try:
        context = await DraftContextService(session).load(draft_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    settings = get_settings()
    service = KnowledgeSearchService(session, settings, build_embedding_provider(settings))
    return await service.definitions(
        DefinitionSearchRequest(
            query=payload.query,
            source_ids=context.source_ids,
            document_type_key=context.document_type_key,
            document_level=context.document_level,
            exact_term=payload.exact_term,
            max_results=payload.max_results,
            include_conflicting=payload.include_conflicting,
        )
    )
