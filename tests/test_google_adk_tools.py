from app.domain.schemas.checklist import SourceChunk
from app.domain.schemas.rule import BusinessRuleDefinition
from app.integrations.google_adk.schemas import AuthoritySnapshot, SemanticEvaluationPacket
from app.integrations.google_adk.tools import EvaluationToolset
from tests.markdown_helpers import mapped_section, parsed


def build_packet() -> SemanticEvaluationPacket:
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
            "evaluation": {"handler": "grounded_claim_v1"},
        }
    )
    content = parsed("## Requirements\n\nAccess reviews shall occur annually.")
    target = mapped_section(content, "requirements")
    return SemanticEvaluationPacket(
        evaluator_key="grounded_claim_v1",
        document_type_key="policy",
        document_level="enterprise",
        target_scope="section",
        run_mode="full",
        rule=rule,
        target_section=target,
        related_sections=[],
        source_chunks=[
            SourceChunk(
                source_id="enterprise-policy",
                chunk_id="6.2",
                title="Enterprise Access Policy",
                authority_class="enterprise_policy",
                text="Information owners must review access at least annually.",
            ),
            SourceChunk(
                source_id="old-guide",
                chunk_id="3.1",
                title="Legacy Guide",
                authority_class="approved_guidance",
                text="Access reviews may occur every two years.",
            ),
        ],
        authority=AuthoritySnapshot(
            key="enterprise-policy-v1",
            precedence=["enterprise_policy", "approved_guidance"],
            conflict_behavior="needs_review",
            missing_authority_behavior="needs_review",
        ),
    )


def test_source_search_prefers_higher_authority_for_equal_relevance() -> None:
    toolset = EvaluationToolset(build_packet())
    functions = {function.__name__: function for function in toolset.functions()}
    result = functions["search_authoritative_sources"](
        "annual access review",
        max_results=2,
    )
    assert result["results"][0]["source_id"] == "enterprise-policy"


def test_toolset_exposes_only_read_only_tools() -> None:
    toolset = EvaluationToolset(build_packet())
    assert toolset.allowed_tool_names == {
        "list_related_sections",
        "search_authoritative_sources",
        "get_source_chunk",
        "get_document_facts",
        "get_prior_rule_results",
    }
