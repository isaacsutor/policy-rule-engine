import asyncio
import json
from pathlib import Path

from sqlalchemy import select

from app.db.models import (
    BusinessRule,
    Document,
    DocumentRevision,
    DocumentType,
    DraftKnowledgeSource,
    DraftMaterial,
    KnowledgeSource,
    RuleApplicability,
    SectionType,
)
from app.domain.embeddings.disabled import DisabledEmbeddingProvider
from app.domain.schemas.knowledge import KnowledgeSourceCreate
from app.domain.services.knowledge_ingestion import KnowledgeIngestionService
from app.db.session import get_session_factory
from app.domain.schemas.rule import BusinessRuleCreate
from app.domain.services.document_parser import parse_document_markdown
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
    {"key": "purpose", "display_name": "Purpose", "aliases": ["Policy Purpose", "Objective"]},
    {"key": "scope", "display_name": "Scope", "aliases": ["Applicability", "Policy Scope"]},
    {"key": "definitions", "display_name": "Definitions", "aliases": ["Terms", "Key Definitions"]},
    {
        "key": "roles_and_responsibilities",
        "display_name": "Roles and Responsibilities",
        "aliases": ["Responsibilities", "Roles & Responsibilities", "Roles"],
    },
    {
        "key": "requirements",
        "display_name": "Requirements",
        "aliases": ["Policy Requirements", "Controls"],
    },
    {"key": "exceptions", "display_name": "Exceptions", "aliases": ["Exemptions", "Waivers"]},
    {
        "key": "references",
        "display_name": "References",
        "aliases": ["Related Documents", "Authorities"],
    },
    {
        "key": "procedure_steps",
        "display_name": "Procedure Steps",
        "aliases": ["Procedure", "Process", "Steps"],
    },
    {
        "key": "revision_history",
        "display_name": "Revision History",
        "aliases": ["Change History", "Version History"],
    },
]


async def seed_catalog(session) -> None:
    for item in DOCUMENT_TYPES:
        existing = await session.scalar(
            select(DocumentType).where(DocumentType.key == item["key"])
        )
        if existing is None:
            session.add(DocumentType(**item))
    for item in SECTION_TYPES:
        existing = await session.scalar(
            select(SectionType).where(SectionType.key == item["key"])
        )
        if existing is None:
            session.add(
                SectionType(
                    key=item["key"],
                    display_name=item["display_name"],
                    heading_aliases_json=item["aliases"],
                )
            )
        else:
            existing.heading_aliases_json = item["aliases"]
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


async def seed_knowledge(session) -> None:
    service = KnowledgeIngestionService(session, DisabledEmbeddingProvider())
    for path in sorted(Path("examples/knowledge").glob("*.json")):
        payload = KnowledgeSourceCreate.model_validate(json.loads(path.read_text()))
        await service.ingest(payload)


async def seed_sample_draft(session) -> None:
    existing = await session.scalar(
        select(Document).where(Document.title == "Sample Access Review Policy")
    )
    if existing is not None:
        return
    document_type = await session.scalar(
        select(DocumentType).where(DocumentType.key == "policy")
    )
    assert document_type is not None
    markdown = (
        "# Sample Access Review Policy\n\n"
        "## Purpose\n\nEstablish requirements for periodic access reviews.\n\n"
        "## Requirements\n\nSystem Owners shall review access periodically.\n"
    )
    parsed = await parse_document_markdown(session, markdown)
    draft = Document(
        title="Sample Access Review Policy",
        document_type=document_type,
        document_level="enterprise",
        metadata_json={"sample": True},
    )
    revision = DocumentRevision(
        document=draft,
        revision_number=1,
        raw_markdown=markdown,
        parsed_content_json=parsed.model_dump(mode="json"),
        content_json=parsed.model_dump(mode="json"),
        change_summary="Initial sample revision",
        created_by="seed",
    )
    session.add_all([draft, revision])
    await session.flush()
    sources = list((await session.scalars(select(KnowledgeSource))).all())
    for priority, source in enumerate(sources, start=1):
        session.add(
            DraftKnowledgeSource(
                document_id=draft.id,
                knowledge_source_id=source.id,
                priority=priority,
                role="grounding",
            )
        )
    session.add(
        DraftMaterial(
            document_id=draft.id,
            title="Revision request",
            material_kind="brain_dump",
            content=(
                "Update the draft to require annual access reviews and preserve unrelated "
                "language. Clarify the accountable System Owner role."
            ),
        )
    )


async def main() -> None:
    async with get_session_factory()() as session:
        await seed_catalog(session)
        await seed_rules(session)
        await session.commit()
        await seed_knowledge(session)
        await seed_sample_draft(session)
        await session.commit()
    print("Seed data loaded.")


if __name__ == "__main__":
    asyncio.run(main())
