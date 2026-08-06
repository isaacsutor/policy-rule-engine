import json
from copy import deepcopy
from typing import Any


def _bounded(value: Any, max_chars: int) -> Any:
    serialized = json.dumps(value, default=str)
    if len(serialized) <= max_chars:
        return value
    return {
        "truncated": True,
        "original_characters": len(serialized),
        "preview": serialized[:max_chars],
    }


def build_before_tool_callback(
    *,
    allowed_tool_names: set[str],
    audit_log: list[dict[str, Any]],
    max_argument_chars: int,
):
    """Create an ADK callback that authorizes and audits read-only tool calls."""

    def before_tool_callback(tool: Any, args: dict[str, Any], tool_context: Any) -> dict | None:
        tool_name = str(getattr(tool, "name", "unknown"))
        agent_name = str(getattr(tool_context, "agent_name", "unknown"))
        argument_chars = len(json.dumps(args, default=str))
        entry = {
            "phase": "before",
            "tool_name": tool_name,
            "agent_name": agent_name,
            "argument_chars": argument_chars,
        }
        audit_log.append(entry)

        if tool_name not in allowed_tool_names:
            entry["blocked"] = True
            entry["reason"] = "tool_not_allowlisted"
            return {
                "error": "Tool execution blocked by the policy rule engine allowlist.",
                "tool_name": tool_name,
            }
        if argument_chars > max_argument_chars:
            entry["blocked"] = True
            entry["reason"] = "arguments_too_large"
            return {
                "error": "Tool arguments exceeded the configured size limit.",
                "tool_name": tool_name,
            }
        return None

    return before_tool_callback


def build_after_tool_callback(
    *,
    audit_log: list[dict[str, Any]],
    max_result_chars: int,
):
    """Create an ADK callback that audits and bounds tool results sent to the model."""

    def after_tool_callback(
        tool: Any,
        args: dict[str, Any],
        tool_context: Any,
        tool_response: dict[str, Any],
    ) -> dict[str, Any] | None:
        tool_name = str(getattr(tool, "name", "unknown"))
        agent_name = str(getattr(tool_context, "agent_name", "unknown"))
        bounded = _bounded(deepcopy(tool_response), max_result_chars)
        was_truncated = bounded is not tool_response and bool(
            isinstance(bounded, dict) and bounded.get("truncated")
        )
        audit_log.append(
            {
                "phase": "after",
                "tool_name": tool_name,
                "agent_name": agent_name,
                "result_truncated": was_truncated,
            }
        )
        return bounded if was_truncated else None

    return after_tool_callback
