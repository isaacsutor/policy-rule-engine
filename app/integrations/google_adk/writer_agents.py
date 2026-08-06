from typing import Any

from app.core.config import Settings
from app.integrations.google_adk.callbacks import (
    build_after_tool_callback,
    build_before_tool_callback,
)


def build_writer_structured_agent(
    *,
    LlmAgent: Any,
    types: Any,
    settings: Settings,
    agent_name: str,
    instruction: str,
    output_schema: type,
) -> Any:
    return LlmAgent(
        name=agent_name,
        description="A bounded stage in the governed policy document writing workflow.",
        model=settings.adk_model,
        instruction=instruction,
        output_schema=output_schema,
        generate_content_config=types.GenerateContentConfig(
            temperature=settings.adk_temperature,
            max_output_tokens=max(settings.adk_max_output_tokens, 8192),
        ),
    )


def build_writer_tool_agent(
    *,
    LlmAgent: Any,
    types: Any,
    settings: Settings,
    agent_name: str,
    instruction: str,
    toolset: Any,
    tool_audit: list[dict[str, Any]],
) -> Any:
    return LlmAgent(
        name=agent_name,
        description="Researches approved knowledge sources using read-only tools.",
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
            temperature=0.0,
            max_output_tokens=max(settings.adk_max_output_tokens, 4096),
        ),
    )
