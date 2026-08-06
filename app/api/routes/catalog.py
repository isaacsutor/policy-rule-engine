"""Administration endpoints for document and section type catalogs."""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import SessionDep
from app.core.authority import get_authority_config
from app.db.models import DocumentType, SectionType
from app.domain.schemas.catalog import (
    DocumentTypeCreate,
    DocumentTypeRead,
    SectionTypeCreate,
    SectionTypeRead,
)

router = APIRouter(prefix="/catalog", tags=["catalog"])


@router.post(
    "/document-types",
    response_model=DocumentTypeRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a document type",
    description="Administrative endpoint for a reusable document classification and its default authority configuration.",
)
async def create_document_type(
    payload: DocumentTypeCreate, session: SessionDep
) -> DocumentType:
    """Add a document type that drafts can reference at creation time."""

    try:
        get_authority_config(payload.default_authority_config_key)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    row = DocumentType(**payload.model_dump())
    session.add(row)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Document type key already exists") from exc
    await session.refresh(row)
    return row


@router.get(
    "/document-types",
    response_model=list[DocumentTypeRead],
    summary="List document types",
    description="Lists classifications available when creating a draft and mapping rule applicability.",
)
async def list_document_types(session: SessionDep) -> list[DocumentType]:
    """Return all configured document types."""

    return list((await session.scalars(select(DocumentType).order_by(DocumentType.key))).all())


@router.post(
    "/section-types",
    response_model=SectionTypeRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a section type",
    description="Administrative endpoint for a semantic section type and the Markdown heading aliases that map to it.",
)
async def create_section_type(
    payload: SectionTypeCreate, session: SessionDep
) -> SectionTypeRead:
    """Add a recognized section type used by parser mapping and rule applicability."""

    row = SectionType(
        key=payload.key,
        display_name=payload.display_name,
        description=payload.description,
        heading_aliases_json=payload.heading_aliases,
    )
    session.add(row)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Section type key already exists") from exc
    await session.refresh(row)
    return SectionTypeRead(
        id=row.id,
        key=row.key,
        display_name=row.display_name,
        description=row.description,
        heading_aliases=row.heading_aliases_json or [],
    )


@router.get(
    "/section-types",
    response_model=list[SectionTypeRead],
    summary="List section types",
    description="Lists section types and heading aliases used to derive structure from raw Markdown.",
)
async def list_section_types(session: SessionDep) -> list[SectionTypeRead]:
    """Return all configured parser section mappings."""

    rows = list((await session.scalars(select(SectionType).order_by(SectionType.key))).all())
    return [
        SectionTypeRead(
            id=row.id,
            key=row.key,
            display_name=row.display_name,
            description=row.description,
            heading_aliases=row.heading_aliases_json or [],
        )
        for row in rows
    ]
