from collections import Counter
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.core.enums import EvaluationStatus, ResultDisposition, RunMode, RunStatus, TargetScope
from app.domain.schemas.document import DocumentContent


class EvidenceItem(BaseModel):
    type: str
    message: str | None = None
    location: dict[str, Any] = Field(default_factory=dict)
    data: dict[str, Any] = Field(default_factory=dict)


class SuggestedAction(BaseModel):
    action: str
    target_id: str | None = None
    replacement_text: str | None = None
    rationale: str | None = None
    supported_by: list[str] = Field(default_factory=list)


class EvaluationOutcome(BaseModel):
    status: EvaluationStatus
    message: str
    confidence: float | None = Field(default=None, ge=0, le=1)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    suggested_actions: list[SuggestedAction] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RunChecklistRequest(BaseModel):
    document_revision_id: UUID | None = None
    document_type_key: str | None = None
    document_level: str | None = None
    content: DocumentContent | None = None
    run_mode: RunMode = RunMode.FULL
    target_section_ids: list[str] = Field(default_factory=list)
    include_document_rules: bool = False

    @model_validator(mode="after")
    def validate_source(self) -> "RunChecklistRequest":
        using_revision = self.document_revision_id is not None
        using_inline = (
            self.document_type_key is not None
            and self.document_level is not None
            and self.content is not None
        )
        if using_revision == using_inline:
            raise ValueError(
                "Provide either document_revision_id or document_type_key/document_level/content"
            )
        return self


class RuleResultRead(BaseModel):
    id: UUID
    rule_key: str
    rule_version: str
    rule_name: str
    category: str
    blocking: bool
    target_scope: TargetScope
    target_id: str | None
    section_id: str | None
    section_type_key: str | None
    evaluation_status: EvaluationStatus
    disposition: ResultDisposition
    severity: str
    confidence: float | None
    message: str
    evidence: list[dict[str, Any]]
    suggested_actions: list[dict[str, Any]]
    fingerprint: str


class ChecklistSummary(BaseModel):
    total: int = 0
    counts: dict[str, int] = Field(default_factory=dict)
    blocking_failures: int = 0
    pass_rate: float = 0

    @classmethod
    def from_statuses(
        cls, statuses: list[EvaluationStatus], blocking_failures: int
    ) -> "ChecklistSummary":
        counts = Counter(status.value for status in statuses)
        evaluated = counts[EvaluationStatus.PASS.value] + counts[EvaluationStatus.FAIL.value]
        pass_rate = counts[EvaluationStatus.PASS.value] / evaluated if evaluated else 0
        return cls(
            total=len(statuses),
            counts=dict(counts),
            blocking_failures=blocking_failures,
            pass_rate=round(pass_rate, 4),
        )


class RuleRunRead(BaseModel):
    id: UUID
    status: RunStatus
    run_mode: RunMode
    document_revision_id: UUID | None
    document_type_key: str
    document_level: str
    authority_config_key: str
    summary: ChecklistSummary
    results: list[RuleResultRead]
