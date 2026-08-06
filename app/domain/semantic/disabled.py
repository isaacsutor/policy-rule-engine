from app.core.enums import EvaluationStatus
from app.domain.evaluators.base import RuleEvaluationContext
from app.domain.schemas.checklist import EvaluationOutcome


class DisabledSemanticEvaluationProvider:
    """Safe default: semantic rules remain visible and never auto-pass."""

    name = "disabled"

    async def evaluate(
        self,
        evaluator_key: str,
        context: RuleEvaluationContext,
    ) -> EvaluationOutcome:
        return EvaluationOutcome(
            status=EvaluationStatus.NOT_EVALUATED,
            message=(
                f"Evaluator '{evaluator_key}' requires a configured semantic provider. "
                "The rule remains visible but was not guessed or auto-passed."
            ),
            metadata={
                "semantic_provider": self.name,
                "semantic_provider_required": True,
                "rubric": context.rule.evaluation.parameters.get("rubric"),
            },
        )
