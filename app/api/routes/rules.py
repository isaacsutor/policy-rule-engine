"""Administration endpoints for versioned business rules and applicability mappings."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.api.deps import SessionDep
from app.core.enums import RuleCapability, TargetScope
from app.db.models import BusinessRule, RuleApplicability
from app.domain.evaluators import registry
from app.domain.repositories.rule_repository import (
    get_applicable_rule_bindings,
    get_document_type,
    get_section_type,
)
from app.domain.schemas.rule import (
    ApplicableRuleRead,
    ApplicabilityCreate,
    BusinessRuleCreate,
    BusinessRuleRead,
)
from app.domain.services.fingerprints import checksum_json

router = APIRouter(prefix="/rules", tags=["rules"])


def serialize_rule(row: BusinessRule) -> BusinessRuleRead:
    applicability = []
    for item in row.applicability:
        applicability.append(
            {
                "id": str(item.id),
                "document_type_key": item.document_type.key,
                "target_scope": item.target_scope,
                "section_type_key": item.section_type.key if item.section_type else None,
                "enabled": item.enabled,
                "conditions": item.conditions_json,
            }
        )
    return BusinessRuleRead(
        id=row.id,
        rule_key=row.rule_key,
        version=row.version,
        name=row.name,
        description=row.description,
        category=row.category,
        status=row.status,
        severity=row.severity,
        blocking=row.blocking,
        evaluator_key=row.evaluator_key,
        definition_json=row.definition_json,
        checksum=row.checksum,
        applicability=applicability,
    )


async def build_applicability(
    *, session: SessionDep, rule: BusinessRule, items: list[ApplicabilityCreate]
) -> list[RuleApplicability]:
    rows: list[RuleApplicability] = []
    for item in items:
        document_type = await get_document_type(session, item.document_type_key)
        if document_type is None:
            raise HTTPException(
                status_code=422,
                detail=f"Unknown document type: {item.document_type_key}",
            )
        section_type = None
        if item.section_type_key is not None:
            section_type = await get_section_type(session, item.section_type_key)
            if section_type is None:
                raise HTTPException(
                    status_code=422,
                    detail=f"Unknown section type: {item.section_type_key}",
                )
        row = RuleApplicability(
            business_rule=rule,
            document_type=document_type,
            section_type=section_type,
            target_scope=item.target_scope.value,
            enabled=item.enabled,
            conditions_json=item.conditions,
        )
        session.add(row)
        rows.append(row)
    return rows


@router.post("", response_model=BusinessRuleRead, status_code=status.HTTP_201_CREATED, summary="Create a business rule", description="Creates an immutable rule version and its document-type/section-type applicability mappings.")
async def create_rule(payload: BusinessRuleCreate, session: SessionDep) -> BusinessRuleRead:
    """Validate and persist a rule definition plus separate applicability records."""
    definition = payload.rule
    if registry.get(definition.evaluation.handler) is None:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Unknown evaluator handler",
                "handler": definition.evaluation.handler,
                "registered_handlers": registry.keys(),
            },
        )
    definition_json = definition.model_dump(mode="json")
    row = BusinessRule(
        rule_key=definition.rule_key,
        version=definition.version,
        name=definition.name,
        description=definition.description,
        category=definition.category,
        status=definition.status.value,
        severity=definition.severity.value,
        blocking=definition.blocking,
        evaluator_key=definition.evaluation.handler,
        definition_json=definition_json,
        checksum=checksum_json(definition_json),
    )
    session.add(row)
    await build_applicability(session=session, rule=row, items=payload.applicability)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Rule version or applicability mapping already exists",
        ) from exc
    statement = (
        select(BusinessRule)
        .options(
            selectinload(BusinessRule.applicability).selectinload(
                RuleApplicability.document_type
            ),
            selectinload(BusinessRule.applicability).selectinload(
                RuleApplicability.section_type
            ),
        )
        .where(BusinessRule.id == row.id)
    )
    created = await session.scalar(statement)
    assert created is not None
    return serialize_rule(created)


@router.get("", response_model=list[BusinessRuleRead], summary="List business rules", description="Lists rule versions with their separate document and section applicability mappings.")
async def list_rules(
    session: SessionDep,
    status_filter: str | None = Query(default=None, alias="status"),
    category: str | None = None,
) -> list[BusinessRuleRead]:
    """Return rules for administration and debugging."""

    statement = select(BusinessRule).options(
        selectinload(BusinessRule.applicability).selectinload(RuleApplicability.document_type),
        selectinload(BusinessRule.applicability).selectinload(RuleApplicability.section_type),
    )
    if status_filter:
        statement = statement.where(BusinessRule.status == status_filter)
    if category:
        statement = statement.where(BusinessRule.category == category)
    statement = statement.order_by(BusinessRule.rule_key, BusinessRule.version)
    rows = (await session.scalars(statement)).all()
    return [serialize_rule(row) for row in rows]


@router.get("/applicable", response_model=list[ApplicableRuleRead], summary="Preview applicable rules", description="Administrative preview of rule resolution for a document type, optional section type, and capability. Operational draft actions resolve this automatically.")
async def list_applicable_rules(
    session: SessionDep,
    document_type_key: str,
    section_type_key: str | None = None,
    capability: RuleCapability | None = None,
) -> list[ApplicableRuleRead]:
    """Preview the deterministic applicability resolver without running a draft."""
    section_types = {section_type_key} if section_type_key else None
    bindings = await get_applicable_rule_bindings(
        session,
        document_type_key=document_type_key,
        section_type_keys=section_types,
        capability=capability,
    )
    return [
        ApplicableRuleRead(
            rule_id=binding.rule.id,
            rule_key=binding.rule.rule_key,
            version=binding.rule.version,
            name=binding.rule.name,
            category=binding.rule.category,
            severity=binding.rule.severity,
            blocking=binding.rule.blocking,
            target_scope=TargetScope(binding.applicability.target_scope),
            section_type_key=binding.section_type_key,
            definition=binding.definition,
        )
        for binding in bindings
    ]


@router.get("/{rule_id}", response_model=BusinessRuleRead, summary="Get a business rule", description="Returns one rule version and all of its applicability mappings.")
async def get_rule(rule_id: UUID, session: SessionDep) -> BusinessRuleRead:
    """Retrieve a versioned rule definition."""
    statement = (
        select(BusinessRule)
        .options(
            selectinload(BusinessRule.applicability).selectinload(
                RuleApplicability.document_type
            ),
            selectinload(BusinessRule.applicability).selectinload(
                RuleApplicability.section_type
            ),
        )
        .where(BusinessRule.id == rule_id)
    )
    row = await session.scalar(statement)
    if row is None:
        raise HTTPException(status_code=404, detail="Rule not found")
    return serialize_rule(row)


@router.post("/{rule_id}/applicability", response_model=BusinessRuleRead, summary="Add rule applicability", description="Adds document-type or section-type applicability records without modifying the rule JSON or any draft.")
async def add_rule_applicability(
    rule_id: UUID, payload: list[ApplicabilityCreate], session: SessionDep
) -> BusinessRuleRead:
    """Attach additional applicability mappings to an existing rule version."""

    statement = (
        select(BusinessRule)
        .options(selectinload(BusinessRule.applicability))
        .where(BusinessRule.id == rule_id)
    )
    rule = await session.scalar(statement)
    if rule is None:
        raise HTTPException(status_code=404, detail="Rule not found")
    await build_applicability(session=session, rule=rule, items=payload)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Applicability mapping already exists") from exc
    return await get_rule(rule_id, session)
