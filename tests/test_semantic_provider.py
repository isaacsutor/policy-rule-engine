import pytest

from app.core.authority import get_authority_config
from app.core.enums import EvaluationStatus, RunMode, TargetScope
from app.domain.evaluators import RuleEvaluationContext, registry
from app.domain.schemas.checklist import EvaluationOutcome
from app.domain.schemas.rule import BusinessRuleDefinition
from app.domain.semantic import configure_semantic_provider, reset_semantic_provider
from tests.markdown_helpers import mapped_section, parsed


class FakeSemanticProvider:
    name = "fake"

    async def evaluate(self, evaluator_key: str, context: RuleEvaluationContext):
        return EvaluationOutcome(
            status=EvaluationStatus.PASS,
            message=(
                f"{evaluator_key} evaluated "
                f"{context.section.internal_id if context.section else 'document'}"
            ),
            confidence=0.95,
        )


@pytest.mark.asyncio
async def test_semantic_evaluator_delegates_to_configured_provider() -> None:
    configure_semantic_provider(FakeSemanticProvider())
    try:
        evaluator = registry.get("semantic_rubric_v1")
        assert evaluator is not None
        content = parsed(
            "## Purpose\n\nThis policy establishes access review requirements."
        )
        section = mapped_section(content, "purpose")
        rule = BusinessRuleDefinition.model_validate(
            {
                "rule_key": "POLICY.SEMANTIC.001",
                "version": "1.0.0",
                "name": "Purpose is clear",
                "description": "The purpose must clearly state the intended outcome.",
                "category": "quality",
                "status": "active",
                "severity": "medium",
                "blocking": False,
                "evaluation": {
                    "handler": "semantic_rubric_v1",
                    "parameters": {"rubric": "Determine whether the purpose is clear."},
                },
            }
        )
        context = RuleEvaluationContext(
            rule=rule,
            document_type_key="policy",
            document_level="enterprise",
            target_scope=TargetScope.SECTION,
            content=content,
            section=section,
            authority_config=get_authority_config("enterprise-policy-v1"),
            run_mode=RunMode.FULL,
        )
        outcome = await evaluator.evaluate(context)
        assert outcome.status == EvaluationStatus.PASS
        assert section.internal_id in outcome.message
    finally:
        reset_semantic_provider()
