from uuid import UUID

from fastapi import APIRouter, HTTPException

from app.api.deps import SessionDep
from app.domain.schemas.checklist import RunChecklistRequest, RuleRunRead
from app.domain.services.checklist_runner import ChecklistRunner

router = APIRouter(prefix="/checklists", tags=["checklists"])


@router.post("/runs", response_model=RuleRunRead)
async def run_checklist(payload: RunChecklistRequest, session: SessionDep) -> RuleRunRead:
    try:
        return await ChecklistRunner(session).run(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/runs/{run_id}", response_model=RuleRunRead)
async def get_checklist_run(run_id: UUID, session: SessionDep) -> RuleRunRead:
    run = await ChecklistRunner(session).get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Checklist run not found")
    return run
