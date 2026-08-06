"""Draft-scoped autocomplete and business-rule remediation endpoints."""

from uuid import UUID

from fastapi import APIRouter, HTTPException

from app.api.deps import SessionDep
from app.core.config import get_settings
from app.db.models import AssistanceRun
from app.domain.assistance import build_assistance_provider
from app.domain.assistance.disabled import AssistanceUnavailableError
from app.domain.schemas.assistance import (
    AutocompleteResult,
    DraftAutocompleteRequest,
    DraftRemediationRequest,
    RemediationResult,
)
from app.domain.services.assistance_service import AutocompleteService, RemediationService
from app.domain.services.markdown_patch import PatchApplicationError
from app.integrations.google_adk.assistance_runtime import AdkAssistanceUnavailableError

router = APIRouter(prefix="/drafts/{draft_id}", tags=["draft-assistance"])


@router.post(
    "/autocomplete",
    response_model=AutocompleteResult,
    summary="Generate a rule-compliant completion",
    description=(
        "Uses the Markdown stored on the draft revision and the supplied cursor or selection. "
        "The backend resolves section context, business rules, registered sources, related "
        "documents, definitions, authority hierarchy, and persistent working materials."
    ),
)
async def autocomplete(
    draft_id: UUID,
    payload: DraftAutocompleteRequest,
    session: SessionDep,
) -> AutocompleteResult:
    """Return a validated completion without requiring the frontend to resend draft context."""

    settings = get_settings()
    service = AutocompleteService(session, settings, build_assistance_provider(settings))
    try:
        return await service.complete_for_draft(draft_id, payload)
    except (AssistanceUnavailableError, AdkAssistanceUnavailableError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/remediations",
    response_model=RemediationResult,
    summary="Remediate checklist findings",
    description=(
        "Builds minimal Markdown patches for selected findings from a checklist run belonging to "
        "the draft. If no checklist run is supplied, the latest completed run is used. Grounding "
        "and rule validation are resolved entirely by the backend."
    ),
)
async def remediate(
    draft_id: UUID,
    payload: DraftRemediationRequest,
    session: SessionDep,
) -> RemediationResult:
    """Generate, apply temporarily, and validate rule-driven remediation patches."""

    settings = get_settings()
    service = RemediationService(session, settings, build_assistance_provider(settings))
    try:
        return await service.remediate_for_draft(draft_id, payload)
    except (AssistanceUnavailableError, AdkAssistanceUnavailableError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except PatchApplicationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get(
    "/assistance-runs/{run_id}",
    summary="Get an assistance run",
    description="Returns a persisted autocomplete or remediation run after verifying draft ownership.",
)
async def get_assistance_run(
    draft_id: UUID, run_id: UUID, session: SessionDep
) -> dict:
    """Retrieve the audit record for a draft-owned assistance action."""

    run = await session.get(AssistanceRun, run_id)
    if run is None or run.document_id != draft_id:
        raise HTTPException(status_code=404, detail="Assistance run not found for this draft")
    return {
        "id": str(run.id),
        "draft_id": str(run.document_id) if run.document_id else None,
        "revision_id": str(run.document_revision_id) if run.document_revision_id else None,
        "action_type": run.action_type,
        "status": run.status,
        "source_rule_run_id": str(run.source_rule_run_id) if run.source_rule_run_id else None,
        "plan": run.plan_json,
        "output_markdown": run.output_markdown,
        "patches": run.patches_json,
        "validation_run_id": str(run.validation_run_id) if run.validation_run_id else None,
        "result": run.result_json,
        "error_message": run.error_message,
    }
