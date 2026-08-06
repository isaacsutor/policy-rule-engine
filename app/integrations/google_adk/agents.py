from typing import Any

from app.core.config import Settings
from app.integrations.google_adk.callbacks import (
    build_after_tool_callback,
    build_before_tool_callback,
)
from app.integrations.google_adk.schemas import AgentEvaluationResult
from app.integrations.google_adk.tools import EvaluationToolset


def build_structured_judge_agent(
    *,
    LlmAgent: Any,
    types: Any,
    settings: Settings,
    agent_name: str,
    instruction: str,
) -> Any:
    """Build a tool-free judge so structured output is reliable across models."""
    return LlmAgent(
        name=agent_name,
        description="Produces a structured decision for one document business rule.",
        model=settings.adk_model,
        instruction=instruction,
        output_schema=AgentEvaluationResult,
        generate_content_config=types.GenerateContentConfig(
            temperature=settings.adk_temperature,
            max_output_tokens=settings.adk_max_output_tokens,
        ),
    )


def build_evidence_collector_agent(
    *,
    LlmAgent: Any,
    types: Any,
    settings: Settings,
    agent_name: str,
    instruction: str,
    toolset: EvaluationToolset,
    tool_audit: list[dict[str, Any]],
) -> Any:
    """Build a read-only collector with explicit tool authorization callbacks."""
    return LlmAgent(
        name=agent_name,
        description="Collects read-only document and authoritative-source evidence.",
        model=settings.adk_model,
        instruction=instruction,
        tools=toolset.functions(),
        before_tool_callback=build_before_tool_callback(
            allowed_tool_names=toolset.allowed_tool_names,
            audit_log=tool_audit,
            max_argument_chars=settings.adk_max_tool_argument_chars,
        ),
        after_tool_callback=build_after_tool_callback(
            audit_log=tool_audit,
            max_result_chars=settings.adk_max_tool_result_chars,
        ),
        generate_content_config=types.GenerateContentConfig(
            temperature=settings.adk_temperature,
            max_output_tokens=settings.adk_max_output_tokens,
        ),
    )
