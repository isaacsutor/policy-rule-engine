from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import RuleCapability, RuleStatus, TargetScope
from app.db.models import BusinessRule, DocumentType, RuleApplicability, SectionType
from app.domain.schemas.rule import BusinessRuleDefinition


@dataclass(frozen=True, slots=True)
class ApplicableRuleBinding:
    rule: BusinessRule
    applicability: RuleApplicability
    document_type_key: str
    section_type_key: str | None
    definition: BusinessRuleDefinition


async def get_document_type(session: AsyncSession, key: str) -> DocumentType | None:
    return await session.scalar(select(DocumentType).where(DocumentType.key == key))


async def get_section_type(session: AsyncSession, key: str) -> SectionType | None:
    return await session.scalar(select(SectionType).where(SectionType.key == key))


async def get_applicable_rule_bindings(
    session: AsyncSession,
    *,
    document_type_key: str,
    section_type_keys: set[str] | None = None,
    capability: RuleCapability | None = None,
) -> list[ApplicableRuleBinding]:
    statement = (
        select(BusinessRule, RuleApplicability, DocumentType.key, SectionType.key)
        .join(RuleApplicability, RuleApplicability.business_rule_id == BusinessRule.id)
        .join(DocumentType, DocumentType.id == RuleApplicability.document_type_id)
        .outerjoin(SectionType, SectionType.id == RuleApplicability.section_type_id)
        .where(
            DocumentType.key == document_type_key,
            RuleApplicability.enabled.is_(True),
            BusinessRule.status == RuleStatus.ACTIVE.value,
        )
        .order_by(BusinessRule.category, BusinessRule.rule_key, BusinessRule.version)
    )
    rows = (await session.execute(statement)).all()
    bindings: list[ApplicableRuleBinding] = []
    for rule, applicability, resolved_document_type, resolved_section_type in rows:
        definition = BusinessRuleDefinition.model_validate(rule.definition_json)
        if capability is not None and not getattr(definition.capabilities, capability.value):
            continue
        if applicability.target_scope == TargetScope.SECTION.value:
            if section_type_keys is not None and resolved_section_type not in section_type_keys:
                continue
        bindings.append(
            ApplicableRuleBinding(
                rule=rule,
                applicability=applicability,
                document_type_key=resolved_document_type,
                section_type_key=resolved_section_type,
                definition=definition,
            )
        )
    return bindings


async def get_rule(session: AsyncSession, rule_id: UUID) -> BusinessRule | None:
    return await session.get(BusinessRule, rule_id)
