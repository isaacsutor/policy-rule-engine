"""Draft-scoped grounded writing endpoints."""

from uuid import UUID

from fastapi import APIRouter, HTTPException

from app.api.deps import SessionDep
from app.core.config import get_settings
from app.db.models import WritingRun
from app.domain.schemas.writer import DraftWriterRequest, WriterResult
from app.domain.services.markdown_patch import PatchApplicationError
from app.domain.services.writer_service import WriterService
from app.domain.writer import build_writer_provider
from app.domain.writer.disabled import WriterUnavailableError

router = APIRouter(prefix="/drafts/{draft_id}/writing-runs", tags=["draft-writing"])


@router.post(
    "",
    response_model=WriterResult,
    summary="Generate or revise a draft",
    description=(
        "Runs the grounded writer for a stored draft. For scratch mode it creates a complete "
        "Markdown document. For revision mode it loads the selected stored revision and proposes "
        "the smallest patches that satisfy the revision purpose. Registered sources and working "
        "materials are loaded automatically."
    ),
)
async def create_writing_run(
    draft_id: UUID,
    payload: DraftWriterRequest,
    session: SessionDep,
) -> WriterResult:
    """Create a grounded writing run using database-owned draft context."""

    settings = get_settings()
    service = WriterService(session, settings, build_writer_provider(settings))
    try:
        return await service.generate_for_draft(draft_id, payload)
    except WriterUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except PatchApplicationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get(
    "/{run_id}",
    summary="Get a writing run",
    description="Returns the research plan, evidence, writing plan, generated Markdown or patches, and validation results for a draft-owned writing run.",
)
async def get_writer_run(draft_id: UUID, run_id: UUID, session: SessionDep) -> dict:
    """Retrieve an auditable writer run that belongs to the draft."""

    run = await session.get(WritingRun, run_id)
    if run is None or run.document_id != draft_id:
        raise HTTPException(status_code=404, detail="Writing run not found for this draft")
    return {
        "id": str(run.id),
        "draft_id": str(run.document_id) if run.document_id else None,
        "revision_id": str(run.document_revision_id) if run.document_revision_id else None,
        "mode": run.mode,
        "status": run.status,
        "research_plan": run.research_plan_json,
        "research_evidence": run.research_evidence_json,
        "writing_plan": run.writing_plan_json,
        "output_markdown": run.output_markdown,
        "patches": run.patches_json,
        "validation_run_id": str(run.validation_run_id) if run.validation_run_id else None,
        "result": run.result_json,
        "error_message": run.error_message,
    }
