from datetime import date
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.enums import RuleSeverity, RuleStatus, TargetScope


class RuleCapabilities(BaseModel):
    review: bool = True
    draft: bool = False
    suggest: bool = False
    autocomplete: bool = False
    auto_fix: bool = False


class AgentEvaluationConfig(BaseModel):
    """ADK execution settings carried by a rule without embedding agent code."""

    provider: Literal["google_adk"] = "google_adk"
    agent_key: str | None = None
    use_evidence_agent: bool | None = None
    related_section_types: list[str] = Field(default_factory=list)
    max_related_sections: int = Field(default=20, ge=1, le=100)
    max_source_chunks: int = Field(default=12, ge=1, le=100)


class EvaluationConfig(BaseModel):
    handler: str = Field(min_length=1)
    parameters: dict[str, Any] = Field(default_factory=dict)
    require_evidence: bool = False
    pass_threshold: float | None = Field(default=None, ge=0, le=1)
    needs_review_threshold: float | None = Field(default=None, ge=0, le=1)
    agent: AgentEvaluationConfig | None = None


class AuthoringGuidance(BaseModel):
    requirements: list[str] = Field(default_factory=list)
    prohibitions: list[str] = Field(default_factory=list)
    preferred_phrases: list[str] = Field(default_factory=list)
    source_requirements: dict[str, Any] = Field(default_factory=dict)
    suggestion_strategy: str | None = None
    autocomplete_strategy: str | None = None


class RemediationConfig(BaseModel):
    allowed_actions: list[str] = Field(default_factory=list)
    requires_user_confirmation: bool = True


class RuleDependencies(BaseModel):
    requires_artifacts: list[str] = Field(default_factory=list)
    requires_rules: list[str] = Field(default_factory=list)
    invalidated_by_section_types: list[str] = Field(default_factory=list)
    conflicts_with: list[str] = Field(default_factory=list)


class RuleGovernance(BaseModel):
    owner: str | None = None
    approved_by: str | None = None
    effective_date: date | None = None
    supersedes: str | None = None


class BusinessRuleDefinition(BaseModel):
    rule_key: str = Field(pattern=r"^[A-Z0-9][A-Z0-9_\-\.]*$")
    version: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=250)
    description: str = Field(min_length=1)
    category: str = Field(min_length=1, max_length=100)
    status: RuleStatus = RuleStatus.DRAFT
    severity: RuleSeverity = RuleSeverity.MEDIUM
    blocking: bool = False
    tags: list[str] = Field(default_factory=list)
    capabilities: RuleCapabilities = Field(default_factory=RuleCapabilities)
    evaluation: EvaluationConfig
    outcomes: dict[str, Any] = Field(default_factory=dict)
    authoring: AuthoringGuidance = Field(default_factory=AuthoringGuidance)
    remediation: RemediationConfig = Field(default_factory=RemediationConfig)
    dependencies: RuleDependencies = Field(default_factory=RuleDependencies)
    governance: RuleGovernance = Field(default_factory=RuleGovernance)

    @model_validator(mode="after")
    def validate_threshold_order(self) -> "BusinessRuleDefinition":
        pass_threshold = self.evaluation.pass_threshold
        review_threshold = self.evaluation.needs_review_threshold
        if pass_threshold is not None and review_threshold is not None:
            if review_threshold > pass_threshold:
                raise ValueError("needs_review_threshold cannot exceed pass_threshold")
        return self


class ApplicabilityCreate(BaseModel):
    document_type_key: str
    target_scope: TargetScope
    section_type_key: str | None = None
    enabled: bool = True
    conditions: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_scope(self) -> "ApplicabilityCreate":
        if self.target_scope == TargetScope.DOCUMENT and self.section_type_key is not None:
            raise ValueError("document-scope applicability cannot include a section type")
        if self.target_scope == TargetScope.SECTION and self.section_type_key is None:
            raise ValueError("section-scope applicability requires a section type")
        return self


class BusinessRuleCreate(BaseModel):
    rule: BusinessRuleDefinition
    applicability: list[ApplicabilityCreate] = Field(min_length=1)


class ApplicabilityRead(ApplicabilityCreate):
    model_config = ConfigDict(from_attributes=True)
    id: UUID


class BusinessRuleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    rule_key: str
    version: str
    name: str
    description: str
    category: str
    status: str
    severity: str
    blocking: bool
    evaluator_key: str
    definition_json: dict[str, Any]
    checksum: str
    applicability: list[dict[str, Any]] = Field(default_factory=list)


class ApplicableRuleRead(BaseModel):
    rule_id: UUID
    rule_key: str
    version: str
    name: str
    category: str
    severity: str
    blocking: bool
    target_scope: TargetScope
    section_type_key: str | None
    definition: BusinessRuleDefinition
