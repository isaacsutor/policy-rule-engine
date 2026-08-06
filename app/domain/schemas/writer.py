from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.core.enums import PatchOperationType, ResearchScope, WritingMode, WritingStatus
from app.domain.schemas.checklist import ChecklistSummary
from app.domain.schemas.knowledge import DefinitionCandidate, KnowledgeSearchHit, TransientMaterial


class ResearchQuestion(BaseModel):
    query_id: str
    query: str
    purpose: str
    desired_source_types: list[str] = Field(default_factory=list)
    desired_authority_classes: list[str] = Field(default_factory=list)
    target_section_types: list[str] = Field(default_factory=list)
    required: bool = True


class DefinitionNeed(BaseModel):
    term_or_concept: str
    purpose: str
    required: bool = False


class ResearchPlan(BaseModel):
    questions: list[ResearchQuestion] = Field(default_factory=list)
    definition_needs: list[DefinitionNeed] = Field(default_factory=list)
    source_ids_to_inspect: list[UUID] = Field(default_factory=list)
    unresolved_input_questions: list[str] = Field(default_factory=list)


class SectionWritingPlan(BaseModel):
    heading: str
    section_type_key: str | None = None
    purpose: str
    required_points: list[str] = Field(default_factory=list)
    source_ids: list[UUID] = Field(default_factory=list)
    definition_terms: list[str] = Field(default_factory=list)
    change_strategy: Literal[
        "create",
        "preserve",
        "edit_minimally",
        "replace",
        "remove",
    ] = "create"


class WritingPlan(BaseModel):
    document_goal: str
    audience: str | None = None
    approach: str
    sections: list[SectionWritingPlan] = Field(default_factory=list)
    global_constraints: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)


class MarkdownPatchOperation(BaseModel):
    operation: PatchOperationType
    heading_path: list[str] = Field(default_factory=list)
    original_text: str | None = None
    replacement_text: str = ""
    occurrence: int = Field(default=1, ge=1)
    rationale: str
    addressed_requirements: list[str] = Field(default_factory=list)
    supporting_source_ids: list[UUID] = Field(default_factory=list)
    supporting_definition_ids: list[UUID] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_operation(self) -> "MarkdownPatchOperation":
        if self.operation in {PatchOperationType.REPLACE, PatchOperationType.DELETE}:
            if not self.original_text:
                raise ValueError("replace and delete operations require original_text")
        if self.operation != PatchOperationType.APPEND and not self.heading_path:
            raise ValueError("non-append operations require a heading_path")
        return self


class CitationUse(BaseModel):
    source_id: UUID
    chunk_id: UUID | None = None
    claim_or_section: str
    source_location: dict[str, Any] = Field(default_factory=dict)


class DraftWriterRequest(BaseModel):
    """Requests a grounded draft or minimal revision for a stored draft.

    Draft classification, current Markdown, registered sources, and persistent
    working materials are loaded by the backend from the draft ID in the URL.
    """

    mode: WritingMode
    purpose: str = Field(min_length=1)
    revision_reason: str | None = None
    user_instructions: list[str] = Field(default_factory=list)
    target_section_types: list[str] = Field(default_factory=list)
    audience: str | None = None
    revision_id: UUID | None = None
    validate_result: bool = True
    persist_run: bool = True

    @model_validator(mode="after")
    def validate_mode(self) -> "DraftWriterRequest":
        if self.mode == WritingMode.REVISION and not self.revision_reason:
            raise ValueError("revision mode requires revision_reason")
        return self


class WriterRequest(BaseModel):
    mode: WritingMode
    title: str
    document_type_key: str
    document_level: str
    purpose: str = Field(min_length=1)
    revision_reason: str | None = None
    prior_markdown: str | None = None
    source_ids: list[UUID] = Field(default_factory=list)
    materials: list[TransientMaterial] = Field(default_factory=list)
    user_instructions: list[str] = Field(default_factory=list)
    target_section_types: list[str] = Field(default_factory=list)
    audience: str | None = None
    research_scope: ResearchScope = ResearchScope.BOTH
    validate_result: bool = True
    persist_run: bool = True

    @model_validator(mode="after")
    def validate_mode(self) -> "WriterRequest":
        if self.mode == WritingMode.REVISION:
            if not self.prior_markdown:
                raise ValueError("revision mode requires prior_markdown")
            if not self.revision_reason:
                raise ValueError("revision mode requires revision_reason")
        return self


class WriterAgentOutput(BaseModel):
    research_plan: ResearchPlan
    writing_plan: WritingPlan
    markdown: str | None = None
    patches: list[MarkdownPatchOperation] = Field(default_factory=list)
    citations: list[CitationUse] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class WriterResult(BaseModel):
    run_id: UUID | None = None
    draft_id: UUID | None = None
    revision_id: UUID | None = None
    mode: WritingMode
    status: WritingStatus
    markdown: str
    patches: list[MarkdownPatchOperation] = Field(default_factory=list)
    changed_character_ratio: float | None = None
    research_plan: ResearchPlan
    writing_plan: WritingPlan
    sources: list[KnowledgeSearchHit] = Field(default_factory=list)
    definitions: list[DefinitionCandidate] = Field(default_factory=list)
    citations: list[CitationUse] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    validation_run_id: UUID | None = None
    validation_summary: ChecklistSummary | None = None
    warnings: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ScratchDraftAgentResult(BaseModel):
    markdown: str
    citations: list[CitationUse] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


class RevisionPatchAgentResult(BaseModel):
    patches: list[MarkdownPatchOperation]
    citations: list[CitationUse] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
