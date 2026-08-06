import json
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import uuid4

from app.core.config import Settings
from app.integrations.google_adk.assistance_agents import (
    build_assistance_structured_agent,
    build_assistance_tool_agent,
)
from app.integrations.google_adk.schemas import AgentStageTrace


class AdkAssistanceUnavailableError(RuntimeError):
    pass


@dataclass(slots=True)
class AssistanceStageResult:
    text: str
    trace: AgentStageTrace


class AdkAssistanceRuntime(Protocol):
    model_name: str

    async def run_structured(
        self,
        *,
        stage: str,
        agent_name: str,
        instruction: str,
        payload: dict[str, Any],
        output_schema: type,
        max_output_tokens: int,
        temperature: float = 0.0,
    ) -> AssistanceStageResult:
        ...

    async def run_researcher(
        self,
        *,
        stage: str,
        agent_name: str,
        instruction: str,
        payload: dict[str, Any],
        toolset: Any,
    ) -> AssistanceStageResult:
        ...


class GoogleAdkAssistanceRuntime:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.model_name = settings.adk_model

    @staticmethod
    def _load_adk() -> tuple[Any, Any, Any, Any, Any]:
        try:
            from google.adk.agents import LlmAgent
            from google.adk.runners import Runner
            from google.adk.sessions import DatabaseSessionService, InMemorySessionService
            from google.genai import types
        except ImportError as exc:
            raise AdkAssistanceUnavailableError(
                "Google ADK is not installed. Install the project with the 'adk' extra."
            ) from exc
        return LlmAgent, Runner, DatabaseSessionService, InMemorySessionService, types

    def _session_service(self, database_service: Any, memory_service: Any) -> Any:
        if self.settings.adk_persist_sessions:
            db_url = self.settings.adk_session_database_url or self.settings.database_url
            return database_service(db_url=db_url)
        return memory_service()

    async def run_structured(
        self,
        *,
        stage: str,
        agent_name: str,
        instruction: str,
        payload: dict[str, Any],
        output_schema: type,
        max_output_tokens: int,
        temperature: float = 0.0,
    ) -> AssistanceStageResult:
        LlmAgent, Runner, DatabaseSessionService, InMemorySessionService, types = self._load_adk()
        agent = build_assistance_structured_agent(
            LlmAgent=LlmAgent,
            types=types,
            settings=self.settings,
            agent_name=agent_name,
            instruction=instruction,
            output_schema=output_schema,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        )
        return await self._run_agent(
            stage=stage,
            agent=agent,
            Runner=Runner,
            DatabaseSessionService=DatabaseSessionService,
            InMemorySessionService=InMemorySessionService,
            types=types,
            payload=payload,
            tool_audit=[],
        )

    async def run_researcher(
        self,
        *,
        stage: str,
        agent_name: str,
        instruction: str,
        payload: dict[str, Any],
        toolset: Any,
    ) -> AssistanceStageResult:
        LlmAgent, Runner, DatabaseSessionService, InMemorySessionService, types = self._load_adk()
        tool_audit: list[dict[str, Any]] = []
        agent = build_assistance_tool_agent(
            LlmAgent=LlmAgent,
            types=types,
            settings=self.settings,
            agent_name=agent_name,
            instruction=instruction,
            toolset=toolset,
            tool_audit=tool_audit,
        )
        return await self._run_agent(
            stage=stage,
            agent=agent,
            Runner=Runner,
            DatabaseSessionService=DatabaseSessionService,
            InMemorySessionService=InMemorySessionService,
            types=types,
            payload=payload,
            tool_audit=tool_audit,
        )

    async def _run_agent(
        self,
        *,
        stage: str,
        agent: Any,
        Runner: Any,
        DatabaseSessionService: Any,
        InMemorySessionService: Any,
        types: Any,
        payload: dict[str, Any],
        tool_audit: list[dict[str, Any]],
    ) -> AssistanceStageResult:
        session_id = str(uuid4())
        user_id = f"assistance-{session_id}"
        session_service = self._session_service(DatabaseSessionService, InMemorySessionService)
        session = await session_service.create_session(
            app_name=self.settings.assistance_adk_app_name,
            user_id=user_id,
            session_id=session_id,
        )
        runner = Runner(
            agent=agent,
            app_name=self.settings.assistance_adk_app_name,
            session_service=session_service,
        )
        message = types.Content(
            role="user",
            parts=[types.Part(text=json.dumps(payload, ensure_ascii=False, default=str))],
        )
        trace = AgentStageTrace(
            stage=stage,
            agent_name=str(agent.name),
            session_id=str(session.id),
        )
        final_text = ""
        try:
            async for event in runner.run_async(
                user_id=user_id,
                session_id=session.id,
                new_message=message,
            ):
                trace.event_count += 1
                if event.is_final_response():
                    trace.final_response_seen = True
                    content = getattr(event, "content", None)
                    parts = getattr(content, "parts", None) or []
                    final_text = "".join(
                        str(getattr(part, "text", "") or "") for part in parts
                    ).strip()
            trace.tool_calls = tool_audit
            if not final_text:
                raise RuntimeError("ADK assistance stage completed without a final response")
            return AssistanceStageResult(text=final_text, trace=trace)
        except Exception as exc:
            trace.error = str(exc)
            trace.tool_calls = tool_audit
            raise
