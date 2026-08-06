from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from app.core.authority import AuthorityConfig
from app.domain.schemas.assistance import (
    AutocompleteAgentResult,
    AutocompleteRequest,
    RemediationAgentOutput,
    RemediationFinding,
    RemediationPatchAgentResult,
    RemediationPlan,
    RemediationRequest,
)
from app.domain.schemas.document import DocumentContent, DocumentSection
from app.domain.schemas.knowledge import DefinitionCandidate, KnowledgeSearchHit
from app.domain.services.knowledge_search import KnowledgeSearchService


@dataclass(slots=True)
class AutocompleteExecutionContext:
    document_type_key: str
    document_level: str
    authority_config: AuthorityConfig
    authority_config_key: str
    rule_contract: list[dict[str, Any]]
    document: DocumentContent
    target_section: DocumentSection | None
    prefix: str
    suffix: str
    sources: list[KnowledgeSearchHit]
    definitions: list[DefinitionCandidate]
    provided_materials: list[dict[str, Any]]


@dataclass(slots=True)
class RemediationExecutionContext:
    document_type_key: str
    document_level: str
    authority_config: AuthorityConfig
    authority_config_key: str
    rule_contract: list[dict[str, Any]]
    document: DocumentContent
    findings: list[RemediationFinding]
    knowledge_search: KnowledgeSearchService


class AssistanceProvider(Protocol):
    name: str

    async def autocomplete(
        self,
        request: AutocompleteRequest,
        context: AutocompleteExecutionContext,
    ) -> AutocompleteAgentResult:
        ...

    async def remediate(
        self,
        request: RemediationRequest,
        context: RemediationExecutionContext,
    ) -> RemediationAgentOutput:
        ...

    async def repair_remediation(
        self,
        *,
        request: RemediationRequest,
        context: RemediationExecutionContext,
        current_markdown: str,
        plan: RemediationPlan,
        remaining_findings: list[RemediationFinding],
        prior_patches: list[dict[str, Any]],
        sources: list[KnowledgeSearchHit],
        definitions: list[DefinitionCandidate],
    ) -> RemediationPatchAgentResult:
        ...
