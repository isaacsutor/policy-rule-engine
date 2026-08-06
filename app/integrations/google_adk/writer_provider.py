from __future__ import annotations

from typing import Any

from app.core.config import Settings
from app.core.enums import WritingMode
from app.domain.schemas.writer import (
    ResearchPlan,
    RevisionPatchAgentResult,
    ScratchDraftAgentResult,
    WriterAgentOutput,
    WriterRequest,
    WritingPlan,
)
from app.domain.writer.base import WriterExecutionContext
from app.integrations.google_adk.writer_prompts import (
    RESEARCHER_INSTRUCTION,
    RESEARCH_PLANNER_INSTRUCTION,
    REVISION_WRITER_INSTRUCTION,
    SCRATCH_WRITER_INSTRUCTION,
    WRITING_PLANNER_INSTRUCTION,
)
from app.integrations.google_adk.writer_runtime import (
    AdkWriterRuntime,
    GoogleAdkWriterRuntime,
)
from app.integrations.google_adk.writer_tools import WriterToolset


class GoogleAdkWriterProvider:
    name = "google_adk"

    def __init__(
        self,
        settings: Settings,
        runtime: AdkWriterRuntime | None = None,
    ) -> None:
        self.settings = settings
        self.runtime = runtime or GoogleAdkWriterRuntime(settings)

    @staticmethod
    def _request_summary(request: WriterRequest) -> dict[str, Any]:
        return {
            "mode": request.mode.value,
            "title": request.title,
            "document_type_key": request.document_type_key,
            "document_level": request.document_level,
            "purpose": request.purpose,
            "revision_reason": request.revision_reason,
            "audience": request.audience,
            "research_scope": request.research_scope.value,
            "target_section_types": request.target_section_types,
            "user_instructions": request.user_instructions,
            "source_ids": [str(value) for value in request.source_ids],
            "provided_materials": [
                {
                    "material_id": item.material_id,
                    "title": item.title,
                    "material_kind": item.material_kind,
                    "authority_class": item.authority_class,
                    "metadata": item.metadata,
                }
                for item in request.materials
            ],
        }

    async def generate(
        self,
        request: WriterRequest,
        context: WriterExecutionContext,
    ) -> WriterAgentOutput:
        request_summary = self._request_summary(request)
        prior_structure = (
            context.prior_document.model_dump(mode="json", exclude={"markdown"})
            if context.prior_document
            else None
        )
        research_stage = await self.runtime.run_structured(
            stage="research_planning",
            agent_name="writer_research_planner",
            instruction=RESEARCH_PLANNER_INSTRUCTION,
            payload={
                "request": request_summary,
                "applicable_rules": context.rule_contract,
                "authority": {
                    "config_key": context.authority_config_key,
                    "precedence": list(context.authority_config.precedence),
                },
                "prior_document_structure": prior_structure,
            },
            output_schema=ResearchPlan,
        )
        research_plan = ResearchPlan.model_validate_json(research_stage.text)
        if len(research_plan.questions) > self.settings.writer_max_research_queries:
            research_plan.questions = research_plan.questions[
                : self.settings.writer_max_research_queries
            ]

        toolset = WriterToolset(request, context)
        evidence_stage = await self.runtime.run_researcher(
            stage="evidence_research",
            agent_name="writer_evidence_researcher",
            instruction=RESEARCHER_INSTRUCTION,
            payload={
                "request": request_summary,
                "research_plan": research_plan.model_dump(mode="json"),
                "instruction": (
                    "Inspect seed sources first when source_ids are present. Use search_provided_materials "
                    "for brain dumps and notes. Use search_definitions for every definition need."
                ),
            },
            toolset=toolset,
        )

        accessed_sources = list(toolset.accessed_sources.values())[
            : self.settings.writer_max_total_source_chunks
        ]
        accessed_definitions = list(toolset.accessed_definitions.values())
        plan_stage = await self.runtime.run_structured(
            stage="writing_planning",
            agent_name="document_writing_planner",
            instruction=WRITING_PLANNER_INSTRUCTION,
            payload={
                "request": request_summary,
                "research_plan": research_plan.model_dump(mode="json"),
                "evidence_memo": evidence_stage.text,
                "accessed_sources": accessed_sources,
                "accessed_definitions": accessed_definitions,
                "applicable_rules": context.rule_contract,
                "prior_document": (
                    context.prior_document.model_dump(mode="json")
                    if context.prior_document
                    else None
                ),
            },
            output_schema=WritingPlan,
        )
        writing_plan = WritingPlan.model_validate_json(plan_stage.text)

        common_payload = {
            "request": request_summary,
            "research_plan": research_plan.model_dump(mode="json"),
            "writing_plan": writing_plan.model_dump(mode="json"),
            "evidence_memo": evidence_stage.text,
            "accessed_sources": accessed_sources,
            "accessed_definitions": accessed_definitions,
            "applicable_rules": context.rule_contract,
            "authority": {
                "config_key": context.authority_config_key,
                "precedence": list(context.authority_config.precedence),
                "conflict_behavior": context.authority_config.conflict_behavior,
            },
        }
        if request.mode == WritingMode.SCRATCH:
            draft_stage = await self.runtime.run_structured(
                stage="scratch_drafting",
                agent_name="compliant_document_drafter",
                instruction=SCRATCH_WRITER_INSTRUCTION,
                payload=common_payload,
                output_schema=ScratchDraftAgentResult,
            )
            draft = ScratchDraftAgentResult.model_validate_json(draft_stage.text)
            output = WriterAgentOutput(
                research_plan=research_plan,
                writing_plan=writing_plan,
                markdown=draft.markdown,
                citations=draft.citations,
                unresolved_questions=draft.unresolved_questions,
                assumptions=draft.assumptions,
            )
        else:
            common_payload["prior_markdown"] = request.prior_markdown
            draft_stage = await self.runtime.run_structured(
                stage="revision_patching",
                agent_name="minimal_change_revision_writer",
                instruction=REVISION_WRITER_INSTRUCTION,
                payload=common_payload,
                output_schema=RevisionPatchAgentResult,
            )
            draft = RevisionPatchAgentResult.model_validate_json(draft_stage.text)
            output = WriterAgentOutput(
                research_plan=research_plan,
                writing_plan=writing_plan,
                patches=draft.patches,
                citations=draft.citations,
                unresolved_questions=draft.unresolved_questions,
                assumptions=draft.assumptions,
            )
        output.metadata = {
            "provider": self.name,
            "model": self.runtime.model_name,
            "research_evidence_memo": evidence_stage.text,
            "accessed_sources": accessed_sources,
            "accessed_definitions": accessed_definitions,
            "stages": [
                research_stage.trace.model_dump(mode="json"),
                evidence_stage.trace.model_dump(mode="json"),
                plan_stage.trace.model_dump(mode="json"),
                draft_stage.trace.model_dump(mode="json"),
            ],
        }
        return output
