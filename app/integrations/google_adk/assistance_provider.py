from __future__ import annotations

from typing import Any

from app.core.config import Settings
from app.core.enums import WritingMode
from app.domain.assistance.base import (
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
from app.domain.schemas.writer import WriterRequest
from app.domain.writer.base import WriterExecutionContext
from app.integrations.google_adk.assistance_prompts import (
    AUTOCOMPLETE_INSTRUCTION,
    REMEDIATION_PATCH_INSTRUCTION,
    REMEDIATION_REPAIR_INSTRUCTION,
    REMEDIATION_RESEARCH_INSTRUCTION,
    REMEDIATION_TRIAGE_INSTRUCTION,
)
from app.integrations.google_adk.assistance_runtime import (
    AdkAssistanceRuntime,
    GoogleAdkAssistanceRuntime,
)
from app.integrations.google_adk.writer_tools import WriterToolset


class GoogleAdkAssistanceProvider:
    name = "google_adk"

    def __init__(
        self,
        settings: Settings,
        runtime: AdkAssistanceRuntime | None = None,
    ) -> None:
        self.settings = settings
        self.runtime = runtime or GoogleAdkAssistanceRuntime(settings)

    async def autocomplete(
        self,
        request: AutocompleteRequest,
        context: AutocompleteExecutionContext,
    ) -> AutocompleteAgentResult:
        stage = await self.runtime.run_structured(
            stage="autocomplete",
            agent_name="rule_compliant_autocomplete",
            instruction=AUTOCOMPLETE_INSTRUCTION,
            payload={
                "instruction": request.instruction,
                "maximum_completion_characters": request.max_completion_characters,
                "replace_range": {
                    "start": request.selection_start
                    if request.selection_start is not None
                    else request.cursor_offset,
                    "end": request.selection_end
                    if request.selection_end is not None
                    else request.cursor_offset,
                },
                "document_context": {
                    "prefix": context.prefix,
                    "suffix": context.suffix,
                    "section_type_key": (
                        context.target_section.section_type_key
                        if context.target_section
                        else None
                    ),
                    "heading_path": (
                        context.target_section.heading_path if context.target_section else []
                    ),
                },
                "applicable_rules": context.rule_contract,
                "authority": {
                    "config_key": context.authority_config_key,
                    "precedence": list(context.authority_config.precedence),
                    "conflict_behavior": context.authority_config.conflict_behavior,
                },
                "authoritative_sources": [
                    item.model_dump(mode="json") for item in context.sources
                ],
                "definitions": [
                    item.model_dump(mode="json") for item in context.definitions
                ],
                "provided_materials": context.provided_materials,
            },
            output_schema=AutocompleteAgentResult,
            max_output_tokens=min(max(self.settings.adk_max_output_tokens, 512), 4096),
            temperature=self.settings.autocomplete_temperature,
        )
        result = AutocompleteAgentResult.model_validate_json(stage.text)
        result.metadata = {
            "provider": self.name,
            "model": self.runtime.model_name,
            "stage": stage.trace.model_dump(mode="json"),
        }
        return result

    @staticmethod
    def _tool_request(
        request: RemediationRequest,
        context: RemediationExecutionContext,
    ) -> WriterRequest:
        return WriterRequest(
            mode=WritingMode.REVISION,
            title="Business-rule remediation",
            document_type_key=context.document_type_key,
            document_level=context.document_level,
            purpose=request.user_goal or "Remediate selected business-rule findings.",
            revision_reason=request.user_goal or "Resolve selected checklist findings.",
            prior_markdown=context.document.markdown,
            source_ids=request.source_ids,
            materials=request.materials,
            research_scope=request.research_scope,
            validate_result=False,
            persist_run=False,
        )

    @staticmethod
    def _writer_context(context: RemediationExecutionContext) -> WriterExecutionContext:
        return WriterExecutionContext(
            authority_config=context.authority_config,
            authority_config_key=context.authority_config_key,
            rule_contract=context.rule_contract,
            prior_document=context.document,
            knowledge_search=context.knowledge_search,
        )

    async def remediate(
        self,
        request: RemediationRequest,
        context: RemediationExecutionContext,
    ) -> RemediationAgentOutput:
        triage_stage = await self.runtime.run_structured(
            stage="remediation_triage",
            agent_name="rule_finding_triage_and_conflict_analyst",
            instruction=REMEDIATION_TRIAGE_INSTRUCTION,
            payload={
                "user_goal": request.user_goal,
                "strategy": request.strategy.value,
                "findings": [item.model_dump(mode="json") for item in context.findings],
                "applicable_rules": context.rule_contract,
                "document_structure": context.document.model_dump(
                    mode="json", exclude={"markdown"}
                ),
                "authority": {
                    "config_key": context.authority_config_key,
                    "precedence": list(context.authority_config.precedence),
                    "conflict_behavior": context.authority_config.conflict_behavior,
                },
            },
            output_schema=RemediationPlan,
            max_output_tokens=max(self.settings.adk_max_output_tokens, 4096),
        )
        plan = RemediationPlan.model_validate_json(triage_stage.text)

        tool_request = self._tool_request(request, context)
        toolset = WriterToolset(tool_request, self._writer_context(context))
        evidence_stage = await self.runtime.run_researcher(
            stage="remediation_research",
            agent_name="remediation_evidence_researcher",
            instruction=REMEDIATION_RESEARCH_INSTRUCTION,
            payload={
                "plan": plan.model_dump(mode="json"),
                "findings": [item.model_dump(mode="json") for item in context.findings],
                "instruction": (
                    "Research only queries and terms in the plan. Inspect explicitly selected "
                    "source documents when present."
                ),
            },
            toolset=toolset,
        )
        sources = list(toolset.accessed_sources.values())[
            : self.settings.writer_max_total_source_chunks
        ]
        definitions = list(toolset.accessed_definitions.values())

        patch_stage = await self.runtime.run_structured(
            stage="remediation_patching",
            agent_name="business_rules_remediation_writer",
            instruction=REMEDIATION_PATCH_INSTRUCTION,
            payload={
                "user_goal": request.user_goal,
                "strategy": request.strategy.value,
                "maximum_patch_operations": request.max_patch_operations,
                "plan": plan.model_dump(mode="json"),
                "findings": [item.model_dump(mode="json") for item in context.findings],
                "current_markdown": context.document.markdown,
                "evidence_memo": evidence_stage.text,
                "accessed_sources": sources,
                "accessed_definitions": definitions,
                "applicable_rules": context.rule_contract,
            },
            output_schema=RemediationPatchAgentResult,
            max_output_tokens=max(self.settings.adk_max_output_tokens, 8192),
        )
        patches = RemediationPatchAgentResult.model_validate_json(patch_stage.text)
        return RemediationAgentOutput(
            plan=plan,
            patches=patches.patches,
            citations=patches.citations,
            unresolved_questions=[
                *plan.unresolved_questions,
                *patches.unresolved_questions,
            ],
            assumptions=patches.assumptions,
            metadata={
                "provider": self.name,
                "model": self.runtime.model_name,
                "research_evidence_memo": evidence_stage.text,
                "accessed_sources": sources,
                "accessed_definitions": definitions,
                "stages": [
                    triage_stage.trace.model_dump(mode="json"),
                    evidence_stage.trace.model_dump(mode="json"),
                    patch_stage.trace.model_dump(mode="json"),
                ],
            },
        )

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
        stage = await self.runtime.run_structured(
            stage="remediation_repair",
            agent_name="remediation_validation_repair",
            instruction=REMEDIATION_REPAIR_INSTRUCTION,
            payload={
                "user_goal": request.user_goal,
                "strategy": request.strategy.value,
                "maximum_patch_operations": request.max_patch_operations,
                "plan": plan.model_dump(mode="json"),
                "remaining_findings": [
                    item.model_dump(mode="json") for item in remaining_findings
                ],
                "current_markdown": current_markdown,
                "prior_patches": prior_patches,
                "accessed_sources": [item.model_dump(mode="json") for item in sources],
                "accessed_definitions": [
                    item.model_dump(mode="json") for item in definitions
                ],
                "applicable_rules": context.rule_contract,
            },
            output_schema=RemediationPatchAgentResult,
            max_output_tokens=max(self.settings.adk_max_output_tokens, 8192),
        )
        result = RemediationPatchAgentResult.model_validate_json(stage.text)
        result.metadata = {
            "provider": self.name,
            "model": self.runtime.model_name,
            "stage": stage.trace.model_dump(mode="json"),
        }
        return result
