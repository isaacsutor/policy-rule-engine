from app.domain.assistance.base import (
    AssistanceProvider,
    AutocompleteExecutionContext,
    RemediationExecutionContext,
)
from app.domain.schemas.assistance import (
    AutocompleteAgentResult,
    AutocompleteRequest,
    RemediationAgentOutput,
    RemediationFinding,
    RemediationPatchAgentResult,
    RemediationPlan,
    RemediationRequest,
)
from app.domain.schemas.knowledge import DefinitionCandidate, KnowledgeSearchHit


class AssistanceUnavailableError(RuntimeError):
    pass


class DisabledAssistanceProvider(AssistanceProvider):
    name = "disabled"

    async def autocomplete(
        self,
        request: AutocompleteRequest,
        context: AutocompleteExecutionContext,
    ) -> AutocompleteAgentResult:
        raise AssistanceUnavailableError(
            "Authoring assistance is disabled. Set ASSISTANCE_PROVIDER=google_adk."
        )

    async def remediate(
        self,
        request: RemediationRequest,
        context: RemediationExecutionContext,
    ) -> RemediationAgentOutput:
        raise AssistanceUnavailableError(
            "Authoring assistance is disabled. Set ASSISTANCE_PROVIDER=google_adk."
        )

    async def repair_remediation(
        self,
        *,
        request: RemediationRequest,
        context: RemediationExecutionContext,
        current_markdown: str,
        plan: RemediationPlan,
        remaining_findings: list[RemediationFinding],
        prior_patches: list[dict],
        sources: list[KnowledgeSearchHit],
        definitions: list[DefinitionCandidate],
    ) -> RemediationPatchAgentResult:
        raise AssistanceUnavailableError(
            "Authoring assistance is disabled. Set ASSISTANCE_PROVIDER=google_adk."
        )
