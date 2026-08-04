import asyncio
import json
from pathlib import Path

from sqlalchemy import select

from app.db.models import BusinessRule, DocumentType, RuleApplicability, SectionType
from app.db.session import AsyncSessionLocal
from app.domain.schemas.rule import BusinessRuleCreate
from app.domain.services.fingerprints import checksum_json

DOCUMENT_TYPES = [
    {
        "key": "policy",
        "display_name": "Policy",
        "description": "A document that establishes mandatory organizational direction.",
        "default_authority_config_key": "enterprise-policy-v1",
    },
    {
        "key": "procedure",
        "display_name": "Procedure",
        "description": "A document that defines executable steps for implementing policy.",
        "default_authority_config_key": "enterprise-policy-v1",
    },
    {
        "key": "technical_standard",
        "display_name": "Technical Standard",
        "description": "A document that defines mandatory technical requirements.",
        "default_authority_config_key": "enterprise-policy-v1",
    },
]

SECTION_TYPES = [
    ("purpose", "Purpose"),
    ("scope", "Scope"),
    ("definitions", "Definitions"),
    ("roles_and_responsibilities", "Roles and Responsibilities"),
    ("requirements", "Requirements"),
    ("exceptions", "Exceptions"),
    ("references", "References"),
    ("procedure_steps", "Procedure Steps"),
    ("revision_history", "Revision History"),
]


async def seed_catalog(session) -> None:
    for item in DOCUMENT_TYPES:
        existing = await session.scalar(
            select(DocumentType).where(DocumentType.key == item["key"])
        )
        if existing is None:
            session.add(DocumentType(**item))
    for key, display_name in SECTION_TYPES:
        existing = await session.scalar(select(SectionType).where(SectionType.key == key))
        if existing is None:
            session.add(SectionType(key=key, display_name=display_name))
    await session.flush()


async def seed_rules(session) -> None:
    rule_files = sorted(Path("examples/rules").glob("*.json"))
    for path in rule_files:
        payload = BusinessRuleCreate.model_validate(json.loads(path.read_text()))
        definition = payload.rule
        rule = await session.scalar(
            select(BusinessRule).where(
                BusinessRule.rule_key == definition.rule_key,
                BusinessRule.version == definition.version,
            )
        )
        if rule is None:
            definition_json = definition.model_dump(mode="json")
            rule = BusinessRule(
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
            session.add(rule)
            await session.flush()

        for applicability in payload.applicability:
            document_type = await session.scalar(
                select(DocumentType).where(
                    DocumentType.key == applicability.document_type_key
                )
            )
            assert document_type is not None
            section_type = None
            if applicability.section_type_key:
                section_type = await session.scalar(
                    select(SectionType).where(
                        SectionType.key == applicability.section_type_key
                    )
                )
                assert section_type is not None
            statement = select(RuleApplicability).where(
                RuleApplicability.business_rule_id == rule.id,
                RuleApplicability.document_type_id == document_type.id,
                RuleApplicability.section_type_id
                == (section_type.id if section_type else None),
            )
            existing = await session.scalar(statement)
            if existing is None:
                session.add(
                    RuleApplicability(
                        business_rule_id=rule.id,
                        document_type_id=document_type.id,
                        section_type_id=section_type.id if section_type else None,
                        target_scope=applicability.target_scope.value,
                        enabled=applicability.enabled,
                        conditions_json=applicability.conditions,
                    )
                )


async def main() -> None:
    async with AsyncSessionLocal() as session:
        await seed_catalog(session)
        await seed_rules(session)
        await session.commit()
    print("Seed data loaded.")


if __name__ == "__main__":
    asyncio.run(main())
