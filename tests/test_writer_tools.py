from types import SimpleNamespace

from app.core.authority import get_authority_config
from app.core.enums import ResearchScope, WritingMode
from app.domain.schemas.writer import WriterRequest
from app.domain.writer.base import WriterExecutionContext
from app.integrations.google_adk.writer_tools import WriterToolset


def context():
    return WriterExecutionContext(
        authority_config=get_authority_config("enterprise-policy-v1"),
        authority_config_key="enterprise-policy-v1",
        rule_contract=[],
        prior_document=None,
        knowledge_search=SimpleNamespace(repository=None),
    )


def test_provided_material_scope_does_not_expose_kb_tools() -> None:
    request = WriterRequest(
        mode=WritingMode.SCRATCH,
        title="Draft",
        document_type_key="policy",
        document_level="enterprise",
        purpose="Draft from notes.",
        research_scope=ResearchScope.PROVIDED_MATERIALS,
    )
    names = WriterToolset(request, context()).allowed_tool_names

    assert "search_provided_materials" in names
    assert "search_knowledge_base" not in names
    assert "search_definitions" not in names


def test_knowledge_scope_does_not_expose_material_search() -> None:
    request = WriterRequest(
        mode=WritingMode.SCRATCH,
        title="Draft",
        document_type_key="policy",
        document_level="enterprise",
        purpose="Draft from authoritative sources.",
        research_scope=ResearchScope.KNOWLEDGE_BASE,
    )
    names = WriterToolset(request, context()).allowed_tool_names

    assert "search_knowledge_base" in names
    assert "search_definitions" in names
    assert "search_provided_materials" not in names
