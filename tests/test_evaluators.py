import pytest

from app.core.authority import get_authority_config
from app.core.enums import EvaluationStatus, RunMode, TargetScope
from app.domain.evaluators import RuleEvaluationContext, registry
from app.domain.schemas.document import DocumentContent, DocumentSection
from app.domain.schemas.rule import BusinessRuleDefinition


def rule(handler: str, parameters: dict) -> BusinessRuleDefinition:
    return BusinessRuleDefinition.model_validate(
        {
            "rule_key": "POLICY.TEST.001",
            "version": "1.0.0",
            "name": "Test",
            "description": "Test rule",
            "category": "test",
            "status": "active",
            "severity": "medium",
            "blocking": False,
            "evaluation": {"handler": handler, "parameters": parameters},
        }
    )


def context(
    business_rule: BusinessRuleDefinition,
    content: DocumentContent,
    section: DocumentSection | None,
    scope: TargetScope,
) -> RuleEvaluationContext:
    return RuleEvaluationContext(
        rule=business_rule,
        document_type_key="policy",
        document_level="enterprise",
        target_scope=scope,
        content=content,
        section=section,
        authority_config=get_authority_config("enterprise-policy-v1"),
        run_mode=RunMode.FULL,
    )


@pytest.mark.asyncio
async def test_required_section_fails_for_missing_section() -> None:
    evaluator = registry.get("required_section_v1")
    assert evaluator is not None
    content = DocumentContent(
        sections=[
            DocumentSection(
                id="purpose-1", section_type_key="purpose", title="Purpose", body="Text"
            )
        ]
    )
    outcome = await evaluator.evaluate(
        context(
            rule("required_section_v1", {"section_type_keys": ["purpose", "scope"]}),
            content,
            None,
            TargetScope.DOCUMENT,
        )
    )
    assert outcome.status == EvaluationStatus.FAIL
    assert outcome.evidence[0].data["section_type_key"] == "scope"


@pytest.mark.asyncio
async def test_document_content_accepts_raw_markdown_heading() -> None:
    content = DocumentContent(markdown="# Policy\n\nThis is the full policy text.")
    assert content.section_type_keys() == {"policy"}
    sections = content.sections_or_markdown_sections()
    assert len(sections) == 1
    assert sections[0].id == "policy"
    assert sections[0].section_type_key == "policy"
    assert sections[0].body.startswith("This is the full policy text.")


@pytest.mark.asyncio
async def test_markdown_without_headings_is_document_section() -> None:
    content = DocumentContent(markdown="This is the full policy text.")
    assert content.section_type_keys() == {"document"}
    sections = content.sections_or_markdown_sections()
    assert len(sections) == 1
    assert sections[0].id == "document"
    assert sections[0].section_type_key == "document"
    assert sections[0].body == "This is the full policy text."


@pytest.mark.asyncio
async def test_markdown_sections_are_extracted_from_headings() -> None:
    markdown = "# Purpose\n\nThis policy defines the purpose.\n\n# Scope\n\nThis policy applies to everyone."
    content = DocumentContent(markdown=markdown)
    sections = content.sections_or_markdown_sections()
    assert len(sections) == 2
    assert sections[0].id == "purpose"
    assert sections[0].section_type_key == "purpose"
    assert sections[0].title == "Purpose"
    assert "defines the purpose" in sections[0].body
    assert sections[1].id == "scope"
    assert sections[1].section_type_key == "scope"
    assert sections[1].title == "Scope"
    assert "applies to everyone" in sections[1].body


@pytest.mark.asyncio
async def test_prohibited_phrase_finds_all_occurrences() -> None:
    evaluator = registry.get("prohibited_phrase_v1")
    assert evaluator is not None
    section = DocumentSection(
        id="req-1",
        section_type_key="requirements",
        title="Requirements",
        body="Review as needed. Update AS NEEDED after approval.",
    )
    content = DocumentContent(sections=[section])
    outcome = await evaluator.evaluate(
        context(
            rule("prohibited_phrase_v1", {"phrases": ["as needed"]}),
            content,
            section,
            TargetScope.SECTION,
        )
    )
    assert outcome.status == EvaluationStatus.FAIL
    assert len(outcome.evidence) == 2


@pytest.mark.asyncio
async def test_max_words_passes_at_limit() -> None:
    evaluator = registry.get("max_words_v1")
    assert evaluator is not None
    section = DocumentSection(
        id="purpose-1",
        section_type_key="purpose",
        title="Purpose",
        body="one two three four five",
    )
    outcome = await evaluator.evaluate(
        context(
            rule("max_words_v1", {"maximum": 5}),
            DocumentContent(sections=[section]),
            section,
            TargetScope.SECTION,
        )
    )
    assert outcome.status == EvaluationStatus.PASS


@pytest.mark.asyncio
async def test_semantic_rule_is_not_auto_passed_without_provider() -> None:
    evaluator = registry.get("grounded_claim_v1")
    assert evaluator is not None
    section = DocumentSection(
        id="req-1",
        section_type_key="requirements",
        title="Requirements",
        body="The owner shall review access annually.",
    )
    outcome = await evaluator.evaluate(
        context(
            rule("grounded_claim_v1", {"rubric": "Verify grounding."}),
            DocumentContent(sections=[section]),
            section,
            TargetScope.SECTION,
        )
    )
    assert outcome.status == EvaluationStatus.NOT_EVALUATED
