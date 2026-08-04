from collections.abc import Callable

from app.domain.evaluators.base import RuleEvaluator


class EvaluatorRegistry:
    def __init__(self) -> None:
        self._evaluators: dict[str, RuleEvaluator] = {}

    def register(self, evaluator: RuleEvaluator) -> RuleEvaluator:
        if evaluator.key in self._evaluators:
            raise ValueError(f"Evaluator already registered: {evaluator.key}")
        self._evaluators[evaluator.key] = evaluator
        return evaluator

    def get(self, key: str) -> RuleEvaluator | None:
        return self._evaluators.get(key)

    def keys(self) -> list[str]:
        return sorted(self._evaluators)


registry = EvaluatorRegistry()


def register_evaluator(cls: Callable[[], RuleEvaluator]) -> Callable[[], RuleEvaluator]:
    registry.register(cls())
    return cls
