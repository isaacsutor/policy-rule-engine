from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.core.enums import (
    AssistanceStatus,
    EvaluationStatus,
    RemediationStrategy,
    ResearchScope,
)
from app.domain.schemas.checklist import ChecklistSummary
from app.domain.schemas.knowledge import DefinitionCandidate, KnowledgeSearchHit, TransientMaterial
from app.domain.schemas.writer import CitationUse, MarkdownPatchOperation


class DraftAutocompleteRequest(BaseModel):
    """Requests autocomplete against the Markdown stored for a draft.

    The request contains only editor state. Grounding sources, definitions,
    document metadata, rules, and authority hierarchy are resolved server-side.
    """

    cursor_offset: int = Field(ge=0)
    selection_start: int | None = Field(default=None, ge=0)
    selection_end: int | None = Field(default=None, ge=0)
    instruction: str | None = None
    revision_id: UUID | None = None
    max_completion_characters: int = Field(default=800, ge=20, le=5000)
    validate_result: bool = True
    persist_run: bool = False

    @model_validator(mode="after")
    def validate_selection(self) -> "DraftAutocompleteRequest":
        if (self.selection_start is None) != (self.selection_end is None):
            raise ValueError("selection_start and selection_end must be provided together")
        if self.selection_start is not None and self.selection_end is not None:
            if self.selection_start > self.selection_end:
                raise ValueError("selection_start cannot exceed selection_end")
            if not self.selection_start <= self.cursor_offset <= self.selection_end:
                raise ValueError("cursor_offset must fall inside the selected range")
        return self


class AutocompleteRequest(BaseModel):
    document_type_key: str
    document_level: str
    markdown: str
    cursor_offset: int = Field(ge=0)
    selection_start: int | None = Field(default=None, ge=0)
    selection_end: int | None = Field(default=None, ge=0)
    instruction: str | None = None
    grounding_query: str | None = None
    definition_terms: list[str] = Field(default_factory=list)
    source_ids: list[UUID] = Field(default_factory=list)
    materials: list[TransientMaterial] = Field(default_factory=list)
    research_scope: ResearchScope = ResearchScope.BOTH
    max_completion_characters: int = Field(default=800, ge=20, le=5000)
    validate_result: bool = True
    persist_run: bool = False

    @model_validator(mode="after")
    def validate_offsets(self) -> "AutocompleteRequest":
        markdown_length = len(self.markdown)
        if self.cursor_offset > markdown_length:
            raise ValueError("cursor_offset exceeds the Markdown length")
        if (self.selection_start is None) != (self.selection_end is None):
            raise ValueError("selection_start and selection_end must be provided together")
        if self.selection_start is not None and self.selection_end is not None:
            if self.selection_start > self.selection_end:
                raise ValueError("selection_start cannot exceed selection_end")
            if self.selection_end > markdown_length:
                raise ValueError("selection_end exceeds the Markdown length")
            if not self.selection_start <= self.cursor_offset <= self.selection_end:
                raise ValueError("cursor_offset must fall inside the selected range")
        return self


class AutocompleteAgentResult(BaseModel):
    completion_text: str
    confidence: float | None = Field(default=None, ge=0, le=1)
    citations: list[CitationUse] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class AutocompleteResult(BaseModel):
    run_id: UUID | None = None
    draft_id: UUID | None = None
    revision_id: UUID | None = None
    status: AssistanceStatus
    completion_text: str
    replace_start_offset: int
    replace_end_offset: int
    preview_markdown: str
    target_section_type_key: str | None = None
    target_heading_path: list[str] = Field(default_factory=list)
    citations: list[CitationUse] = Field(default_factory=list)
    sources: list[KnowledgeSearchHit] = Field(default_factory=list)
    definitions: list[DefinitionCandidate] = Field(default_factory=list)
    validation_run_id: UUID | None = None
    validation_summary: ChecklistSummary | None = None
    safe_to_offer: bool = False
    warnings: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RemediationFinding(BaseModel):
    result_id: UUID
    rule_key: str
    rule_version: str
    rule_name: str
    category: str
    blocking: bool
    severity: str
    evaluation_status: EvaluationStatus
    message: str
    section_type_key: str | None = None
    section_heading: str | None = None
    section_path: list[str] = Field(default_factory=list)
    section_start_line: int | None = None
    section_end_line: int | None = None
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    suggested_actions: list[dict[str, Any]] = Field(default_factory=list)


class RemediationGroup(BaseModel):
    group_id: str
    result_ids: list[UUID]
    objective: str
    strategy: str
    evidence_queries: list[str] = Field(default_factory=list)
    definition_terms: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    requires_human_decision: bool = False


class RemediationPlan(BaseModel):
    summary: str
    groups: list[RemediationGroup] = Field(default_factory=list)
    global_conflicts: list[str] = Field(default_factory=list)
    preserve_constraints: list[str] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)


class RemediationPatchAgentResult(BaseModel):
    patches: list[MarkdownPatchOperation] = Field(default_factory=list)
    citations: list[CitationUse] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class DraftRemediationRequest(BaseModel):
    """Requests remediation for findings belonging to a stored draft.

    When checklist_run_id is omitted, the backend uses the draft's latest
    completed checklist run. Grounding context is loaded from draft registrations.
    """

    checklist_run_id: UUID | None = None
    result_ids: list[UUID] = Field(default_factory=list)
    include_statuses: list[EvaluationStatus] = Field(
        default_factory=lambda: [EvaluationStatus.FAIL, EvaluationStatus.NEEDS_REVIEW]
    )
    user_goal: str | None = None
    strategy: RemediationStrategy = RemediationStrategy.MINIMAL
    validate_result: bool = True
    persist_run: bool = True
    max_repair_iterations: int | None = Field(default=None, ge=0, le=5)
    max_patch_operations: int = Field(default=30, ge=1, le=200)


class RemediationRequest(BaseModel):
    rule_run_id: UUID
    result_ids: list[UUID] = Field(default_factory=list)
    include_statuses: list[EvaluationStatus] = Field(
        default_factory=lambda: [EvaluationStatus.FAIL, EvaluationStatus.NEEDS_REVIEW]
    )
    user_goal: str | None = None
    strategy: RemediationStrategy = RemediationStrategy.MINIMAL
    source_ids: list[UUID] = Field(default_factory=list)
    materials: list[TransientMaterial] = Field(default_factory=list)
    research_scope: ResearchScope = ResearchScope.BOTH
    validate_result: bool = True
    persist_run: bool = True
    max_repair_iterations: int | None = Field(default=None, ge=0, le=5)
    max_patch_operations: int = Field(default=30, ge=1, le=200)


class RemediationAgentOutput(BaseModel):
    plan: RemediationPlan
    patches: list[MarkdownPatchOperation] = Field(default_factory=list)
    citations: list[CitationUse] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RemediationResult(BaseModel):
    run_id: UUID | None = None
    draft_id: UUID | None = None
    revision_id: UUID | None = None
    status: AssistanceStatus
    source_rule_run_id: UUID
    markdown: str
    patches: list[MarkdownPatchOperation] = Field(default_factory=list)
    changed_character_ratio: float = 0
    remediated_result_ids: list[UUID] = Field(default_factory=list)
    skipped_result_ids: list[UUID] = Field(default_factory=list)
    plan: RemediationPlan
    citations: list[CitationUse] = Field(default_factory=list)
    sources: list[KnowledgeSearchHit] = Field(default_factory=list)
    definitions: list[DefinitionCandidate] = Field(default_factory=list)
    validation_run_id: UUID | None = None
    validation_summary: ChecklistSummary | None = None
    remaining_findings: list[RemediationFinding] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
