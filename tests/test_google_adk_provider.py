import json

import pytest

from app.core.authority import get_authority_config
from app.core.config import Settings
from app.core.enums import EvaluationStatus, RunMode, TargetScope
from app.domain.evaluators.base import RuleEvaluationContext
from app.domain.schemas.rule import BusinessRuleDefinition
from app.integrations.google_adk.provider import GoogleAdkSemanticEvaluationProvider
from app.integrations.google_adk.runtime import AdkStageResult
from app.integrations.google_adk.schemas import AgentStageTrace
from tests.markdown_helpers import mapped_section, parsed


class FakeAdkRuntime:
    model_name = "fake-gemini"

    def __init__(self, judge_result: dict) -> None:
        self.judge_result = judge_result
        self.evidence_calls = 0
        self.judge_calls = 0

    async def run_evidence_collector(self, **kwargs):
        self.evidence_calls += 1
        return AdkStageResult(
            text=json.dumps(
                {
                    "claims": ["Annual access review"],
                    "supporting_chunks": ["enterprise-policy:6.2"],
                }
            ),
            trace=AgentStageTrace(
                stage=kwargs["stage"],
                agent_name=kwargs["agent_name"],
                session_id="evidence-session",
                event_count=3,
                final_response_seen=True,
                tool_calls=[{"tool_name": "search_authoritative_sources"}],
            ),
        )

    async def run_judge(self, **kwargs):
        self.judge_calls += 1
        return AdkStageResult(
            text=json.dumps(self.judge_result),
            trace=AgentStageTrace(
                stage=kwargs["stage"],
                agent_name=kwargs["agent_name"],
                session_id="judge-session",
                event_count=1,
                final_response_seen=True,
            ),
        )


def grounded_context(*, confidence_threshold: float = 0.9) -> RuleEvaluationContext:
    content = parsed(
        "## Requirements\n\nInformation Owners shall review access at least annually."
    )
    section = mapped_section(content, "requirements")
    rule = BusinessRuleDefinition.model_validate(
        {
            "rule_key": "POLICY.GROUND.001",
            "version": "1.0.0",
            "name": "Ground review frequency",
            "description": "Review frequency must follow authoritative guidance.",
            "category": "grounding",
            "status": "active",
            "severity": "high",
            "blocking": True,
            "evaluation": {
                "handler": "grounded_claim_v1",
                "require_evidence": True,
                "pass_threshold": confidence_threshold,
                "needs_review_threshold": 0.5,
                "agent": {
                    "provider": "google_adk",
                    "agent_key": "grounded_claim_workflow",
                },
            },
        }
    )
    return RuleEvaluationContext(
        rule=rule,
        document_type_key="policy",
        document_level="enterprise",
        target_scope=TargetScope.SECTION,
        content=content,
        section=section,
        authority_config=get_authority_config("enterprise-policy-v1"),
        run_mode=RunMode.FULL,
        artifacts={
            "source_chunks": [
                {
                    "source_id": "enterprise-policy",
                    "chunk_id": "6.2",
                    "title": "Enterprise Access Policy",
                    "authority_class": "enterprise_policy",
                    "text": "Information owners must review access at least annually.",
                }
            ]
        },
    )


@pytest.mark.asyncio
async def test_grounded_provider_runs_collector_then_structured_judge() -> None:
    runtime = FakeAdkRuntime(
        {
            "status": "pass",
            "message": "The annual requirement is directly supported.",
            "confidence": 0.97,
            "evidence": [
                {
                    "type": "authoritative_source",
                    "location": {"source_id": "enterprise-policy", "chunk_id": "6.2"},
                    "data": {},
                }
            ],
            "suggested_actions": [],
            "reason_code": "SUPPORTED",
        }
    )
    provider = GoogleAdkSemanticEvaluationProvider(Settings(), runtime=runtime)
    outcome = await provider.evaluate("grounded_claim_v1", grounded_context())
    assert outcome.status == EvaluationStatus.PASS
    assert runtime.evidence_calls == 1
    assert runtime.judge_calls == 1
    assert len(outcome.metadata["stages"]) == 2


@pytest.mark.asyncio
async def test_pass_below_rule_threshold_becomes_needs_review() -> None:
    runtime = FakeAdkRuntime(
        {
            "status": "pass",
            "message": "Probably supported.",
            "confidence": 0.7,
            "evidence": [
                {
                    "type": "authoritative_source",
                    "location": {"source_id": "enterprise-policy", "chunk_id": "6.2"},
                    "data": {},
                }
            ],
            "suggested_actions": [],
        }
    )
    provider = GoogleAdkSemanticEvaluationProvider(Settings(), runtime=runtime)
    outcome = await provider.evaluate(
        "grounded_claim_v1",
        grounded_context(confidence_threshold=0.9),
    )
    assert outcome.status == EvaluationStatus.NEEDS_REVIEW
