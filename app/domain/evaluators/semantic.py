from app.core.enums import EvaluationStatus
from app.domain.evaluators.base import RuleEvaluationContext
from app.domain.evaluators.registry import register_evaluator
from app.domain.schemas.checklist import EvaluationOutcome


class SemanticProviderRequiredEvaluator:
    key = ""

    async def evaluate(self, context: RuleEvaluationContext) -> EvaluationOutcome:
        return EvaluationOutcome(
            status=EvaluationStatus.NOT_EVALUATED,
            message=(
                f"Evaluator '{self.key}' requires a configured semantic/LLM provider. "
                "The rule remains visible but was not guessed or auto-passed."
            ),
            metadata={
                "semantic_provider_required": True,
                "rubric": context.rule.evaluation.parameters.get("rubric"),
            },
        )


@register_evaluator
class SemanticRubricEvaluator(SemanticProviderRequiredEvaluator):
    key = "semantic_rubric_v1"


@register_evaluator
class GroundedClaimEvaluator(SemanticProviderRequiredEvaluator):
    key = "grounded_claim_v1"


@register_evaluator
class CrossSectionConsistencyEvaluator(SemanticProviderRequiredEvaluator):
    key = "cross_section_consistency_v1"
