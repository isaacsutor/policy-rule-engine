from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.deps import SessionDep
from app.db.models import Document, DocumentRevision
from app.domain.repositories.rule_repository import get_document_type
from app.domain.schemas.document import (
    DocumentCreate,
    DocumentRead,
    DocumentRevisionCreate,
    DocumentRevisionRead,
)

router = APIRouter(prefix="/documents", tags=["documents"])


def serialize_document(row: Document) -> DocumentRead:
    latest = max(row.revisions, key=lambda revision: revision.revision_number, default=None)
    return DocumentRead(
        id=row.id,
        title=row.title,
        document_type_key=row.document_type.key,
        document_level=row.document_level,
        metadata=row.metadata_json,
        latest_revision=(
            DocumentRevisionRead.model_validate(latest, from_attributes=True) if latest else None
        ),
    )


@router.post("", response_model=DocumentRead, status_code=status.HTTP_201_CREATED)
async def create_document(payload: DocumentCreate, session: SessionDep) -> DocumentRead:
    document_type = await get_document_type(session, payload.document_type_key)
    if document_type is None:
        raise HTTPException(
            status_code=422, detail=f"Unknown document type: {payload.document_type_key}"
        )
    document = Document(
        title=payload.title,
        document_type=document_type,
        document_level=payload.document_level,
        metadata_json=payload.metadata,
    )
    revision = DocumentRevision(
        document=document,
        revision_number=1,
        content_json=payload.initial_content.model_dump(mode="json"),
        created_by=payload.created_by,
        change_summary="Initial revision",
    )
    session.add_all([document, revision])
    await session.commit()
    statement = (
        select(Document)
        .options(selectinload(Document.document_type), selectinload(Document.revisions))
        .where(Document.id == document.id)
    )
    created = await session.scalar(statement)
    assert created is not None
    return serialize_document(created)


@router.get("/{document_id}", response_model=DocumentRead)
async def get_document(document_id: UUID, session: SessionDep) -> DocumentRead:
    statement = (
        select(Document)
        .options(selectinload(Document.document_type), selectinload(Document.revisions))
        .where(Document.id == document_id)
    )
    document = await session.scalar(statement)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return serialize_document(document)


@router.post(
    "/{document_id}/revisions",
    response_model=DocumentRevisionRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_revision(
    document_id: UUID, payload: DocumentRevisionCreate, session: SessionDep
) -> DocumentRevision:
    document = await session.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    latest_number = await session.scalar(
        select(func.max(DocumentRevision.revision_number)).where(
            DocumentRevision.document_id == document_id
        )
    )
    revision = DocumentRevision(
        document_id=document_id,
        revision_number=(latest_number or 0) + 1,
        content_json=payload.content.model_dump(mode="json"),
        change_summary=payload.change_summary,
        created_by=payload.created_by,
    )
    session.add(revision)
    await session.commit()
    await session.refresh(revision)
    return revision
