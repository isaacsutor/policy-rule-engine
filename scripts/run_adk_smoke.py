"""Run one live Google ADK grounded-rule evaluation without PostgreSQL.

Requires:
    pip install -e '.[adk]'
    gcloud auth application-default login
    GOOGLE_GENAI_USE_VERTEXAI=TRUE
    GOOGLE_CLOUD_PROJECT=...
    GOOGLE_CLOUD_LOCATION=us-central1
"""

import asyncio

from app.core.authority import get_authority_config
from app.core.config import Settings
from app.core.enums import RunMode, TargetScope
from app.domain.evaluators.base import RuleEvaluationContext
from app.domain.schemas.document import DocumentContent, DocumentSection
from app.domain.schemas.rule import BusinessRuleDefinition
from app.integrations.google_adk.provider import GoogleAdkSemanticEvaluationProvider


async def main() -> None:
    settings = Settings(semantic_provider="google_adk")
    section = DocumentSection(
        id="requirements-1",
        section_type_key="requirements",
        title="Requirements",
        body="Information Owners shall review user access at least annually.",
    )
    rule = BusinessRuleDefinition.model_validate(
        {
            "rule_key": "POLICY.GROUNDING.SMOKE",
            "version": "1.0.0",
            "name": "Ground annual access reviews",
            "description": "Review frequency must follow authoritative guidance.",
            "category": "grounding",
            "status": "active",
            "severity": "high",
            "blocking": True,
            "evaluation": {
                "handler": "grounded_claim_v1",
                "parameters": {
                    "rubric": "Determine whether mandatory review frequency is supported."
                },
                "require_evidence": True,
                "pass_threshold": 0.9,
                "needs_review_threshold": 0.6,
                "agent": {
                    "provider": "google_adk",
                    "agent_key": "grounded_claim_workflow",
                    "use_evidence_agent": True,
                },
            },
        }
    )
    context = RuleEvaluationContext(
        rule=rule,
        document_type_key="policy",
        document_level="enterprise",
        target_scope=TargetScope.SECTION,
        content=DocumentContent(sections=[section]),
        section=section,
        authority_config=get_authority_config("enterprise-policy-v1"),
        run_mode=RunMode.FULL,
        artifacts={
            "source_chunks": [
                {
                    "source_id": "POL-ACCESS-001",
                    "chunk_id": "6.2",
                    "title": "Enterprise Access Control Policy",
                    "authority_class": "enterprise_policy",
                    "location": {"section": "6.2"},
                    "text": (
                        "Information Owners must review user access at least annually."
                    ),
                }
            ],
            "document_facts": {},
            "prior_rule_results": [],
        },
    )
    provider = GoogleAdkSemanticEvaluationProvider(settings)
    outcome = await provider.evaluate("grounded_claim_v1", context)
    print(outcome.model_dump_json(indent=2))


if __name__ == "__main__":
    asyncio.run(main())
