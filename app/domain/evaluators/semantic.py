from app.domain.evaluators.base import RuleEvaluationContext
from app.domain.evaluators.registry import register_evaluator
from app.domain.schemas.checklist import EvaluationOutcome
from app.domain.semantic import get_semantic_provider


class SemanticProviderEvaluator:
    key = ""

    async def evaluate(self, context: RuleEvaluationContext) -> EvaluationOutcome:
        provider = get_semantic_provider()
        return await provider.evaluate(self.key, context)


@register_evaluator
class SemanticRubricEvaluator(SemanticProviderEvaluator):
    key = "semantic_rubric_v1"


@register_evaluator
class GroundedClaimEvaluator(SemanticProviderEvaluator):
    key = "grounded_claim_v1"


@register_evaluator
class CrossSectionConsistencyEvaluator(SemanticProviderEvaluator):
    key = "cross_section_consistency_v1"
