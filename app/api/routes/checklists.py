"""Draft-scoped business-rule checklist endpoints."""

from uuid import UUID

from fastapi import APIRouter, HTTPException

from app.api.deps import SessionDep
from app.domain.schemas.checklist import DraftChecklistRequest, RuleRunRead
from app.domain.services.checklist_runner import ChecklistRunner

router = APIRouter(prefix="/drafts/{draft_id}/checklist-runs", tags=["draft-checklists"])


@router.post(
    "",
    response_model=RuleRunRead,
    summary="Run the draft checklist",
    description=(
        "Reviews the Markdown stored for the draft's latest or requested revision. The backend "
        "loads document type, document level, applicable rules, authority hierarchy, registered "
        "sources, related sources, and working materials from PostgreSQL."
    ),
)
async def run_checklist(
    draft_id: UUID,
    payload: DraftChecklistRequest,
    session: SessionDep,
) -> RuleRunRead:
    """Create a persistent checklist run for a stored draft revision."""

    try:
        return await ChecklistRunner(session).run_for_draft(draft_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get(
    "/{run_id}",
    response_model=RuleRunRead,
    summary="Get a draft checklist run",
    description="Returns one checklist run after verifying that it belongs to the draft in the URL.",
)
async def get_checklist_run(
    draft_id: UUID, run_id: UUID, session: SessionDep
) -> RuleRunRead:
    """Retrieve checklist results for a draft-owned run."""

    run = await ChecklistRunner(session).get(run_id)
    if run is None or run.draft_id != draft_id:
        raise HTTPException(status_code=404, detail="Checklist run not found for this draft")
    return run
