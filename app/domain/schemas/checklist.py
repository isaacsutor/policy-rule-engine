from collections import Counter
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.core.enums import EvaluationStatus, ResultDisposition, RunMode, RunStatus, TargetScope
from app.domain.schemas.document import ParseWarning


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


class SourceChunk(BaseModel):
    source_id: str
    chunk_id: str
    text: str
    title: str | None = None
    authority_class: str | None = None
    location: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class EvaluationArtifacts(BaseModel):
    """Read-only evidence supplied to semantic evaluators for this checklist run."""

    source_chunks: list[SourceChunk] = Field(default_factory=list)
    document_facts: dict[str, Any] = Field(default_factory=dict)
    prior_rule_results: list[dict[str, Any]] = Field(default_factory=list)


class DraftChecklistRequest(BaseModel):
    """Action-specific checklist options for a stored draft.

    The backend loads the latest (or requested) draft revision, document
    classification, applicable rules, registered sources, and working materials.
    """

    revision_id: UUID | None = None
    run_mode: RunMode = RunMode.FULL
    target_heading_paths: list[list[str]] = Field(default_factory=list)
    target_section_types: list[str] = Field(default_factory=list)
    cursor_line: int | None = Field(default=None, ge=1)
    include_document_rules: bool = False


class RunChecklistRequest(BaseModel):
    document_revision_id: UUID | None = None
    document_type_key: str | None = None
    document_level: str | None = None
    markdown: str | None = None
    run_mode: RunMode = RunMode.FULL
    target_heading_paths: list[list[str]] = Field(default_factory=list)
    target_section_types: list[str] = Field(default_factory=list)
    cursor_line: int | None = Field(default=None, ge=1)
    include_document_rules: bool = False
    artifacts: EvaluationArtifacts = Field(default_factory=EvaluationArtifacts)

    @model_validator(mode="after")
    def validate_source(self) -> "RunChecklistRequest":
        using_revision = self.document_revision_id is not None
        using_inline = (
            self.document_type_key is not None
            and self.document_level is not None
            and self.markdown is not None
        )
        if using_revision == using_inline:
            raise ValueError(
                "Provide either document_revision_id or "
                "document_type_key/document_level/markdown"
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
    section_internal_id: str | None
    section_type_key: str | None
    section_heading: str | None
    section_path: list[str]
    section_start_line: int | None
    section_end_line: int | None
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
        cls,
        statuses: list[EvaluationStatus],
        blocking_failures: int,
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
    draft_id: UUID | None = None
    status: RunStatus
    run_mode: RunMode
    document_revision_id: UUID | None
    document_type_key: str
    document_level: str
    authority_config_key: str
    parse_warnings: list[ParseWarning] = Field(default_factory=list)
    summary: ChecklistSummary
    results: list[RuleResultRead]
