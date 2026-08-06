from app.domain.semantic.base import SemanticEvaluationProvider
from app.domain.semantic.disabled import DisabledSemanticEvaluationProvider

_provider: SemanticEvaluationProvider = DisabledSemanticEvaluationProvider()


def configure_semantic_provider(provider: SemanticEvaluationProvider) -> None:
    global _provider
    _provider = provider


def get_semantic_provider() -> SemanticEvaluationProvider:
    return _provider


def reset_semantic_provider() -> None:
    configure_semantic_provider(DisabledSemanticEvaluationProvider())
