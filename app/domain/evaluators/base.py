from dataclasses import dataclass, field
from typing import Any, Protocol

from app.core.authority import AuthorityConfig
from app.core.enums import RunMode, TargetScope
from app.domain.schemas.checklist import EvaluationOutcome
from app.domain.schemas.document import DocumentContent, DocumentSection
from app.domain.schemas.rule import BusinessRuleDefinition


@dataclass(slots=True)
class RuleEvaluationContext:
    rule: BusinessRuleDefinition
    document_type_key: str
    document_level: str
    target_scope: TargetScope
    content: DocumentContent
    section: DocumentSection | None
    authority_config: AuthorityConfig
    run_mode: RunMode
    artifacts: dict[str, Any] = field(default_factory=dict)


class RuleEvaluator(Protocol):
    key: str

    async def evaluate(self, context: RuleEvaluationContext) -> EvaluationOutcome:
        ...
