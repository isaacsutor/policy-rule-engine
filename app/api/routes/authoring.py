from fastapi import APIRouter, HTTPException

from app.api.deps import SessionDep
from app.domain.repositories.rule_repository import (
    get_applicable_rule_bindings,
    get_document_type,
    get_section_type,
)
from app.domain.schemas.authoring import AuthoringContract, AuthoringContractRequest
from app.domain.schemas.checklist import RunChecklistRequest, RuleRunRead
from app.domain.services.authoring_contract import compile_authoring_contract
from app.domain.services.checklist_runner import ChecklistRunner

router = APIRouter(prefix="/authoring", tags=["authoring"])


@router.post("/contracts", response_model=AuthoringContract)
async def create_authoring_contract(
    payload: AuthoringContractRequest, session: SessionDep
) -> AuthoringContract:
    if await get_document_type(session, payload.document_type_key) is None:
        raise HTTPException(status_code=422, detail="Unknown document type")
    if await get_section_type(session, payload.section_type_key) is None:
        raise HTTPException(status_code=422, detail="Unknown section type")
    bindings = await get_applicable_rule_bindings(
        session,
        document_type_key=payload.document_type_key,
        section_type_keys={payload.section_type_key},
        capability=payload.capability,
    )
    return compile_authoring_contract(
        document_type_key=payload.document_type_key,
        document_level=payload.document_level,
        section_type_key=payload.section_type_key,
        capability=payload.capability,
        goal=payload.goal,
        bindings=bindings,
    )


@router.post("/validate", response_model=RuleRunRead)
async def validate_authoring_candidate(
    payload: RunChecklistRequest, session: SessionDep
) -> RuleRunRead:
    try:
        return await ChecklistRunner(session).run(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
