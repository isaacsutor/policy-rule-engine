"""Draft aggregate endpoints.

A draft owns its classification, Markdown revisions, registered knowledge sources,
and persistent working materials. Agent and checklist endpoints use the draft ID to
hydrate all of that context server-side.
"""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.api.deps import SessionDep
from app.db.models import (
    Document,
    DocumentRevision,
    DraftKnowledgeSource,
    DraftMaterial,
    KnowledgeSource,
)
from app.domain.repositories.rule_repository import get_document_type
from app.domain.schemas.document import (
    DocumentContent,
    DocumentCreate,
    DocumentRead,
    DocumentRevisionCreate,
    DocumentRevisionRead,
    DraftMaterialCreate,
    DraftMaterialRead,
    DraftSourceRegistrationCreate,
    DraftSourceRegistrationRead,
    MarkdownParseRequest,
)
from app.domain.services.document_parser import parse_document_markdown

router = APIRouter(prefix="/drafts", tags=["drafts"])


def serialize_revision(row: DocumentRevision) -> DocumentRevisionRead:
    """Convert a stored revision into the public Markdown-first representation."""

    markdown = row.raw_markdown or ""
    try:
        parsed = DocumentContent.model_validate(row.parsed_content_json or {})
    except Exception:
        parsed = DocumentContent(markdown=markdown)
    return DocumentRevisionRead(
        id=row.id,
        document_id=row.document_id,
        revision_number=row.revision_number,
        markdown=markdown,
        parsed_document=parsed,
        change_summary=row.change_summary,
        created_by=row.created_by,
    )


def serialize_draft(row: Document) -> DocumentRead:
    """Serialize a draft without requiring the client to resolve related tables."""

    latest = max(row.revisions, key=lambda revision: revision.revision_number, default=None)
    return DocumentRead(
        id=row.id,
        title=row.title,
        document_type_key=row.document_type.key,
        document_level=row.document_level,
        metadata=row.metadata_json,
        latest_revision=serialize_revision(latest) if latest else None,
        registered_source_count=len(row.source_registrations),
        material_count=len([item for item in row.materials if item.status == "active"]),
    )


async def _load_draft(session: SessionDep, draft_id: UUID) -> Document | None:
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
    return await session.scalar(statement)


@router.post(
    "/parse-preview",
    response_model=DocumentContent,
    summary="Preview Markdown parsing",
    description=(
        "Developer/editor utility that previews the section tree the backend would derive "
        "from unsaved Markdown. Normal checklist and agent operations parse the Markdown "
        "already stored on a draft revision and do not use this endpoint."
    ),
)
async def parse_markdown_preview(
    payload: MarkdownParseRequest,
    session: SessionDep,
) -> DocumentContent:
    """Preview derived headings, section mappings, offsets, and parser warnings."""

    return await parse_document_markdown(session, payload.markdown, metadata=payload.metadata)


@router.post(
    "",
    response_model=DocumentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a draft",
    description=(
        "Creates the draft aggregate and stores its document type and level once. "
        "Subsequent checklist, writer, autocomplete, remediation, and search calls only "
        "need the returned draft ID plus action-specific inputs."
    ),
)
async def create_draft(payload: DocumentCreate, session: SessionDep) -> DocumentRead:
    """Create a draft with its initial immutable Markdown revision."""

    document_type = await get_document_type(session, payload.document_type_key)
    if document_type is None:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown document type: {payload.document_type_key}",
        )
    parsed = await parse_document_markdown(
        session, payload.initial_markdown, metadata=payload.metadata
    )
    parsed_json = parsed.model_dump(mode="json")
    draft = Document(
        title=payload.title,
        document_type=document_type,
        document_level=payload.document_level,
        metadata_json=payload.metadata,
    )
    revision = DocumentRevision(
        document=draft,
        revision_number=1,
        raw_markdown=payload.initial_markdown,
        parsed_content_json=parsed_json,
        content_json=parsed_json,
        created_by=payload.created_by,
        change_summary="Initial revision",
    )
    session.add_all([draft, revision])
    await session.commit()
    created = await _load_draft(session, draft.id)
    assert created is not None
    return serialize_draft(created)


@router.get(
    "/{draft_id}",
    response_model=DocumentRead,
    summary="Get a draft",
    description=(
        "Returns the draft's stored classification, metadata, latest Markdown revision, "
        "and counts of registered grounding sources and working materials."
    ),
)
async def get_draft(draft_id: UUID, session: SessionDep) -> DocumentRead:
    """Retrieve the current database-owned context for a draft."""

    draft = await _load_draft(session, draft_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    return serialize_draft(draft)


@router.post(
    "/{draft_id}/revisions",
    response_model=DocumentRevisionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Save a draft revision",
    description=(
        "Stores a new immutable Markdown revision. Frontends should save or autosave a "
        "revision before invoking draft-scoped autocomplete or review when current editor "
        "content must be included."
    ),
)
async def create_revision(
    draft_id: UUID,
    payload: DocumentRevisionCreate,
    session: SessionDep,
) -> DocumentRevisionRead:
    """Persist Markdown and regenerate its derived section tree on the backend."""

    draft = await session.get(Document, draft_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    latest_number = await session.scalar(
        select(func.max(DocumentRevision.revision_number)).where(
            DocumentRevision.document_id == draft_id
        )
    )
    parsed = await parse_document_markdown(
        session, payload.markdown, metadata=draft.metadata_json
    )
    parsed_json = parsed.model_dump(mode="json")
    revision = DocumentRevision(
        document_id=draft_id,
        revision_number=(latest_number or 0) + 1,
        raw_markdown=payload.markdown,
        parsed_content_json=parsed_json,
        content_json=parsed_json,
        change_summary=payload.change_summary,
        created_by=payload.created_by,
    )
    session.add(revision)
    await session.commit()
    await session.refresh(revision)
    return serialize_revision(revision)


@router.post(
    "/{draft_id}/sources",
    response_model=DraftSourceRegistrationRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a grounding source",
    description=(
        "Associates an existing knowledge-repository source with the draft. Once registered, "
        "the backend automatically considers it for checklist evaluation, drafting, "
        "autocomplete, remediation, definition lookup, and draft-scoped search."
    ),
)
async def register_source(
    draft_id: UUID,
    payload: DraftSourceRegistrationCreate,
    session: SessionDep,
) -> DraftSourceRegistrationRead:
    """Create a reusable draft-to-source registration."""

    if await session.get(Document, draft_id) is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    source = await session.get(KnowledgeSource, payload.source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Knowledge source not found")
    row = DraftKnowledgeSource(
        document_id=draft_id,
        knowledge_source_id=source.id,
        role=payload.role,
        priority=payload.priority,
        enabled=payload.enabled,
        include_related_sources=payload.include_related_sources,
        metadata_json=payload.metadata,
    )
    session.add(row)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=409, detail="Source is already registered to this draft"
        ) from exc
    await session.refresh(row)
    return DraftSourceRegistrationRead(
        id=row.id,
        draft_id=draft_id,
        source_id=source.id,
        source_key=source.source_key,
        source_version=source.version,
        title=source.title,
        authority_class=source.authority_class,
        status=source.status,
        role=row.role,
        priority=row.priority,
        enabled=row.enabled,
        include_related_sources=row.include_related_sources,
        metadata=row.metadata_json or {},
    )


@router.get(
    "/{draft_id}/sources",
    response_model=list[DraftSourceRegistrationRead],
    summary="List registered grounding sources",
    description="Lists the repository sources that backend agents and evaluators may use for this draft.",
)
async def list_registered_sources(
    draft_id: UUID, session: SessionDep
) -> list[DraftSourceRegistrationRead]:
    """Return all source registrations and their authority metadata."""

    draft = await _load_draft(session, draft_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    rows = sorted(
        draft.source_registrations,
        key=lambda item: (-item.priority, item.source.title.casefold()),
    )
    return [
        DraftSourceRegistrationRead(
            id=item.id,
            draft_id=draft_id,
            source_id=item.source.id,
            source_key=item.source.source_key,
            source_version=item.source.version,
            title=item.source.title,
            authority_class=item.source.authority_class,
            status=item.source.status,
            role=item.role,
            priority=item.priority,
            enabled=item.enabled,
            include_related_sources=item.include_related_sources,
            metadata=item.metadata_json or {},
        )
        for item in rows
    ]


@router.delete(
    "/{draft_id}/sources/{source_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Unregister a grounding source",
    description="Removes a source from the draft's automatic grounding context without deleting it from the repository.",
)
async def unregister_source(
    draft_id: UUID, source_id: UUID, session: SessionDep
) -> Response:
    """Delete only the draft-to-source association."""

    row = await session.scalar(
        select(DraftKnowledgeSource).where(
            DraftKnowledgeSource.document_id == draft_id,
            DraftKnowledgeSource.knowledge_source_id == source_id,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Draft source registration not found")
    await session.delete(row)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{draft_id}/materials",
    response_model=DraftMaterialRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add draft working material",
    description=(
        "Stores a brain dump, requirement list, notes, prior draft, or other working material "
        "once. Writer, autocomplete, and remediation agents load these records automatically."
    ),
)
async def add_material(
    draft_id: UUID,
    payload: DraftMaterialCreate,
    session: SessionDep,
) -> DraftMaterialRead:
    """Persist reusable draft-specific context instead of resending it per request."""

    if await session.get(Document, draft_id) is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    row = DraftMaterial(
        document_id=draft_id,
        title=payload.title,
        content=payload.content,
        raw_format=payload.raw_format,
        material_kind=payload.material_kind,
        authority_class=payload.authority_class,
        metadata_json=payload.metadata,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return DraftMaterialRead(
        id=row.id,
        draft_id=draft_id,
        title=row.title,
        content=row.content,
        raw_format=row.raw_format,
        material_kind=row.material_kind,
        authority_class=row.authority_class,
        status=row.status,
        metadata=row.metadata_json or {},
    )


@router.get(
    "/{draft_id}/materials",
    response_model=list[DraftMaterialRead],
    summary="List draft working materials",
    description="Returns persistent notes and uploaded textual materials available to the draft's agents.",
)
async def list_materials(draft_id: UUID, session: SessionDep) -> list[DraftMaterialRead]:
    """List active materials registered to the draft."""

    if await session.get(Document, draft_id) is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    rows = list(
        (
            await session.scalars(
                select(DraftMaterial)
                .where(
                    DraftMaterial.document_id == draft_id,
                    DraftMaterial.status == "active",
                )
                .order_by(DraftMaterial.created_at)
            )
        ).all()
    )
    return [
        DraftMaterialRead(
            id=item.id,
            draft_id=draft_id,
            title=item.title,
            content=item.content,
            raw_format=item.raw_format,
            material_kind=item.material_kind,
            authority_class=item.authority_class,
            status=item.status,
            metadata=item.metadata_json or {},
        )
        for item in rows
    ]


@router.delete(
    "/{draft_id}/materials/{material_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove draft working material",
    description="Soft-removes working material from future agent context while preserving its database record.",
)
async def remove_material(
    draft_id: UUID, material_id: UUID, session: SessionDep
) -> Response:
    """Mark a draft material inactive so it is no longer automatically loaded."""

    row = await session.get(DraftMaterial, material_id)
    if row is None or row.document_id != draft_id:
        raise HTTPException(status_code=404, detail="Draft material not found")
    row.status = "inactive"
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
