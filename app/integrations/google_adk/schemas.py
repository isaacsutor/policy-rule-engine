from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

from app.core.enums import EvaluationStatus
from app.domain.evaluators.base import RuleEvaluationContext
from app.domain.schemas.checklist import EvidenceItem, SourceChunk, SuggestedAction
from app.domain.schemas.document import DocumentSection
from app.domain.schemas.rule import BusinessRuleDefinition


class SemanticDecisionStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    NEEDS_REVIEW = "needs_review"
    NOT_APPLICABLE = "not_applicable"


class AuthoritySnapshot(BaseModel):
    key: str
    precedence: list[str]
    conflict_behavior: str
    missing_authority_behavior: str


class SemanticEvaluationPacket(BaseModel):
    evaluation_id: str = Field(default_factory=lambda: str(uuid4()))
    evaluator_key: str
    document_type_key: str
    document_level: str
    target_scope: str
    run_mode: str
    rule: BusinessRuleDefinition
    target_section: DocumentSection | None = None
    related_sections: list[DocumentSection] = Field(default_factory=list)
    source_chunks: list[SourceChunk] = Field(default_factory=list)
    document_facts: dict[str, Any] = Field(default_factory=dict)
    prior_rule_results: list[dict[str, Any]] = Field(default_factory=list)
    authority: AuthoritySnapshot

    @classmethod
    def from_context(
        cls,
        evaluator_key: str,
        context: RuleEvaluationContext,
    ) -> "SemanticEvaluationPacket":
        agent_config = context.rule.evaluation.agent
        related_section_types = set(agent_config.related_section_types if agent_config else [])
        max_related = agent_config.max_related_sections if agent_config else 20

        related_sections = [
            section
            for section in context.content.sections
            if section.internal_id != (context.section.internal_id if context.section else None)
            and (
                not related_section_types
                or section.section_type_key in related_section_types
            )
        ][:max_related]

        source_chunks = [
            SourceChunk.model_validate(item)
            for item in context.artifacts.get("source_chunks", [])
        ]
        max_sources = agent_config.max_source_chunks if agent_config else 12

        return cls(
            evaluator_key=evaluator_key,
            document_type_key=context.document_type_key,
            document_level=context.document_level,
            target_scope=context.target_scope.value,
            run_mode=context.run_mode.value,
            rule=context.rule,
            target_section=context.section,
            related_sections=related_sections,
            source_chunks=source_chunks[:max_sources],
            document_facts=context.artifacts.get("document_facts", {}),
            prior_rule_results=context.artifacts.get("prior_rule_results", []),
            authority=AuthoritySnapshot(
                key=context.authority_config.key,
                precedence=list(context.authority_config.precedence),
                conflict_behavior=context.authority_config.conflict_behavior,
                missing_authority_behavior=context.authority_config.missing_authority_behavior,
            ),
        )


class AgentEvaluationResult(BaseModel):
    """Strict structured output emitted by the tool-free ADK judge agent."""

    status: SemanticDecisionStatus
    message: str = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    suggested_actions: list[SuggestedAction] = Field(default_factory=list)
    reason_code: str | None = None

    def evaluation_status(self) -> EvaluationStatus:
        return EvaluationStatus(self.status.value)


class AgentStageTrace(BaseModel):
    stage: str
    agent_name: str
    session_id: str
    event_count: int = 0
    final_response_seen: bool = False
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    error: str | None = None
