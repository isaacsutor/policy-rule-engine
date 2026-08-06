from typing import Protocol

from app.domain.evaluators.base import RuleEvaluationContext
from app.domain.schemas.checklist import EvaluationOutcome


class SemanticEvaluationProvider(Protocol):
    """Executes LLM-backed rule evaluations behind a stable domain contract."""

    name: str

    async def evaluate(
        self,
        evaluator_key: str,
        context: RuleEvaluationContext,
    ) -> EvaluationOutcome:
        ...
