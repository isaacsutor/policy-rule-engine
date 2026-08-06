import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.core.authority import get_authority_config
from app.core.config import Settings
from app.core.enums import EvaluationStatus
from app.domain.assistance.base import (
    AutocompleteExecutionContext,
    RemediationExecutionContext,
)
from app.domain.markdown import parse_markdown
from app.domain.schemas.assistance import (
    AutocompleteRequest,
    RemediationFinding,
    RemediationRequest,
)
from app.integrations.google_adk.assistance_provider import GoogleAdkAssistanceProvider
from app.integrations.google_adk.assistance_runtime import AssistanceStageResult
from app.integrations.google_adk.schemas import AgentStageTrace

FINDING_ID = uuid4()


class FakeRuntime:
    model_name = "fake-model"

    async def run_structured(self, *, stage, **kwargs):
        outputs = {
            "autocomplete": {
                "completion_text": " review access at least annually.",
                "confidence": 0.95,
                "citations": [],
                "unresolved_questions": [],
                "assumptions": [],
                "metadata": {},
            },
            "remediation_triage": {
                "summary": "Fix vague timing.",
                "groups": [
                    {
                        "group_id": "g1",
                        "result_ids": [str(FINDING_ID)],
                        "objective": "Replace vague timing",
                        "strategy": "minimal replacement",
                        "evidence_queries": [],
                        "definition_terms": [],
                        "conflicts": [],
                        "requires_human_decision": False,
                    }
                ],
                "global_conflicts": [],
                "preserve_constraints": ["Preserve unrelated text"],
                "unresolved_questions": [],
            },
            "remediation_patching": {
                "patches": [
                    {
                        "operation": "replace",
                        "heading_path": ["Policy", "Requirements"],
                        "original_text": "as needed",
                        "replacement_text": "at least annually",
                        "occurrence": 1,
                        "rationale": "Use measurable timing.",
                        "addressed_requirements": ["WORDING-001"],
                        "supporting_source_ids": [],
                        "supporting_definition_ids": [],
                    }
                ],
                "citations": [],
                "unresolved_questions": [],
                "assumptions": [],
                "metadata": {},
            },
            "remediation_repair": {
                "patches": [],
                "citations": [],
                "unresolved_questions": [],
                "assumptions": [],
                "metadata": {},
            },
        }
        return AssistanceStageResult(
            text=json.dumps(outputs[stage]),
            trace=AgentStageTrace(stage=stage, agent_name=stage, session_id=stage),
        )

    async def run_researcher(self, *, stage, **kwargs):
        return AssistanceStageResult(
            text="No external evidence required.",
            trace=AgentStageTrace(stage=stage, agent_name=stage, session_id=stage),
        )


@pytest.mark.asyncio
async def test_autocomplete_agent_returns_bounded_completion() -> None:
    markdown = "# Policy\n\n## Requirements\n\nOwners shall"
    document = parse_markdown(markdown, [])
    provider = GoogleAdkAssistanceProvider(Settings(), runtime=FakeRuntime())
    result = await provider.autocomplete(
        AutocompleteRequest(
            document_type_key="policy",
            document_level="enterprise",
            markdown=markdown,
            cursor_offset=len(markdown),
        ),
        AutocompleteExecutionContext(
            document_type_key="policy",
            document_level="enterprise",
            authority_config=get_authority_config("enterprise-policy-v1"),
            authority_config_key="enterprise-policy-v1",
            rule_contract=[],
            document=document,
            target_section=document.sections[-1],
            prefix=markdown,
            suffix="",
            sources=[],
            definitions=[],
            provided_materials=[],
        ),
    )
    assert result.completion_text.startswith(" review access")
    assert result.metadata["provider"] == "google_adk"


@pytest.mark.asyncio
async def test_remediation_uses_triage_research_and_patch_stages() -> None:
    markdown = "# Policy\n\n## Requirements\n\nOwners review access as needed."
    document = parse_markdown(markdown, [])
    finding = RemediationFinding(
        result_id=FINDING_ID,
        rule_key="WORDING-001",
        rule_version="1.0.0",
        rule_name="Avoid vague timing",
        category="wording",
        blocking=True,
        severity="high",
        evaluation_status=EvaluationStatus.FAIL,
        message="The phrase is vague.",
        section_path=["Policy", "Requirements"],
    )
    provider = GoogleAdkAssistanceProvider(Settings(), runtime=FakeRuntime())
    output = await provider.remediate(
        RemediationRequest(rule_run_id=uuid4()),
        RemediationExecutionContext(
            document_type_key="policy",
            document_level="enterprise",
            authority_config=get_authority_config("enterprise-policy-v1"),
            authority_config_key="enterprise-policy-v1",
            rule_contract=[],
            document=document,
            findings=[finding],
            knowledge_search=SimpleNamespace(repository=None),
        ),
    )
    assert output.plan.groups[0].result_ids == [FINDING_ID]
    assert output.patches[0].original_text == "as needed"
    assert len(output.metadata["stages"]) == 3
