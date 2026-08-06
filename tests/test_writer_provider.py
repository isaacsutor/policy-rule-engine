from types import SimpleNamespace

import pytest

from app.core.authority import get_authority_config
from app.core.config import Settings
from app.core.enums import PatchOperationType, WritingMode
from app.domain.markdown import parse_markdown
from app.domain.schemas.writer import WriterRequest
from app.domain.writer.base import WriterExecutionContext
from app.integrations.google_adk.schemas import AgentStageTrace
from app.integrations.google_adk.writer_provider import GoogleAdkWriterProvider
from app.integrations.google_adk.writer_runtime import WriterStageResult


class FakeRuntime:
    model_name = "fake-model"

    async def run_structured(self, *, stage, **kwargs):
        outputs = {
            "research_planning": '{"questions":[],"definition_needs":[],"source_ids_to_inspect":[],"unresolved_input_questions":[]}',
            "writing_planning": '{"document_goal":"Create policy","approach":"Use supplied facts","sections":[{"heading":"Purpose","purpose":"State purpose","required_points":[],"source_ids":[],"definition_terms":[],"change_strategy":"create"}],"global_constraints":[],"assumptions":[],"unresolved_questions":[]}',
            "scratch_drafting": '{"markdown":"# Policy\\n\\n## Purpose\\n\\nThis policy establishes requirements.","citations":[],"unresolved_questions":[],"assumptions":[]}',
            "revision_patching": '{"patches":[{"operation":"replace","heading_path":["Policy","Requirements"],"original_text":"as needed","replacement_text":"at least annually","occurrence":1,"rationale":"Use a measurable frequency.","addressed_requirements":[],"supporting_source_ids":[],"supporting_definition_ids":[]}],"citations":[],"unresolved_questions":[],"assumptions":[]}',
        }
        return WriterStageResult(
            text=outputs[stage],
            trace=AgentStageTrace(stage=stage, agent_name=stage, session_id=stage),
        )

    async def run_researcher(self, *, stage, **kwargs):
        return WriterStageResult(
            text="No external evidence required for this fixture.",
            trace=AgentStageTrace(stage=stage, agent_name=stage, session_id=stage),
        )


@pytest.mark.asyncio
async def test_scratch_writer_runs_bounded_stages() -> None:
    settings = Settings()
    provider = GoogleAdkWriterProvider(settings, runtime=FakeRuntime())
    context = WriterExecutionContext(
        authority_config=get_authority_config("enterprise-policy-v1"),
        authority_config_key="enterprise-policy-v1",
        rule_contract=[],
        prior_document=None,
        knowledge_search=SimpleNamespace(repository=None),
    )
    output = await provider.generate(
        WriterRequest(
            mode=WritingMode.SCRATCH,
            title="Policy",
            document_type_key="policy",
            document_level="enterprise",
            purpose="Create a policy.",
        ),
        context,
    )

    assert output.markdown.startswith("# Policy")
    assert output.metadata["provider"] == "google_adk"
    assert len(output.metadata["stages"]) == 4


@pytest.mark.asyncio
async def test_revision_writer_returns_patches_not_rewritten_document() -> None:
    prior = "# Policy\n\n## Requirements\n\nOwners review access as needed."
    settings = Settings()
    provider = GoogleAdkWriterProvider(settings, runtime=FakeRuntime())
    context = WriterExecutionContext(
        authority_config=get_authority_config("enterprise-policy-v1"),
        authority_config_key="enterprise-policy-v1",
        rule_contract=[],
        prior_document=parse_markdown(prior, []),
        knowledge_search=SimpleNamespace(repository=None),
    )
    output = await provider.generate(
        WriterRequest(
            mode=WritingMode.REVISION,
            title="Policy",
            document_type_key="policy",
            document_level="enterprise",
            purpose="Clarify review timing.",
            revision_reason="Replace vague frequency.",
            prior_markdown=prior,
        ),
        context,
    )

    assert output.markdown is None
    assert output.patches[0].operation == PatchOperationType.REPLACE
    assert output.patches[0].original_text == "as needed"
