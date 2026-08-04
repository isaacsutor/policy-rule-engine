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
)
async def create_document_type(
    payload: DocumentTypeCreate, session: SessionDep
) -> DocumentType:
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


@router.get("/document-types", response_model=list[DocumentTypeRead])
async def list_document_types(session: SessionDep) -> list[DocumentType]:
    return list((await session.scalars(select(DocumentType).order_by(DocumentType.key))).all())


@router.post(
    "/section-types",
    response_model=SectionTypeRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_section_type(
    payload: SectionTypeCreate, session: SessionDep
) -> SectionType:
    row = SectionType(**payload.model_dump())
    session.add(row)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Section type key already exists") from exc
    await session.refresh(row)
    return row


@router.get("/section-types", response_model=list[SectionTypeRead])
async def list_section_types(session: SessionDep) -> list[SectionType]:
    return list((await session.scalars(select(SectionType).order_by(SectionType.key))).all())
