import json
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import uuid4

from app.core.config import Settings
from app.integrations.google_adk.agents import (
    build_evidence_collector_agent,
    build_structured_judge_agent,
)
from app.integrations.google_adk.schemas import AgentStageTrace
from app.integrations.google_adk.tools import EvaluationToolset


class AdkUnavailableError(RuntimeError):
    pass


@dataclass(slots=True)
class AdkStageResult:
    text: str
    trace: AgentStageTrace


class AdkSemanticRuntime(Protocol):
    model_name: str

    async def run_judge(
        self,
        *,
        stage: str,
        agent_name: str,
        instruction: str,
        payload: dict[str, Any],
    ) -> AdkStageResult:
        ...

    async def run_evidence_collector(
        self,
        *,
        stage: str,
        agent_name: str,
        instruction: str,
        payload: dict[str, Any],
        toolset: EvaluationToolset,
    ) -> AdkStageResult:
        ...


class GoogleAdkRuntime:
    """Thin adapter around Google ADK Runner for one-shot rule evaluations."""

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
            raise AdkUnavailableError(
                "Google ADK is not installed. Install the project with the 'adk' extra."
            ) from exc
        return LlmAgent, Runner, DatabaseSessionService, InMemorySessionService, types

    def _session_service(self, database_service: Any, memory_service: Any) -> Any:
        if self.settings.adk_persist_sessions:
            db_url = self.settings.adk_session_database_url or self.settings.database_url
            return database_service(db_url=db_url)
        return memory_service()

    async def run_judge(
        self,
        *,
        stage: str,
        agent_name: str,
        instruction: str,
        payload: dict[str, Any],
    ) -> AdkStageResult:
        LlmAgent, Runner, DatabaseSessionService, InMemorySessionService, types = (
            self._load_adk()
        )
        agent = build_structured_judge_agent(
            LlmAgent=LlmAgent,
            types=types,
            settings=self.settings,
            agent_name=agent_name,
            instruction=instruction,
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

    async def run_evidence_collector(
        self,
        *,
        stage: str,
        agent_name: str,
        instruction: str,
        payload: dict[str, Any],
        toolset: EvaluationToolset,
    ) -> AdkStageResult:
        LlmAgent, Runner, DatabaseSessionService, InMemorySessionService, types = (
            self._load_adk()
        )
        tool_audit: list[dict[str, Any]] = []
        agent = build_evidence_collector_agent(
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
    ) -> AdkStageResult:
        session_id = str(uuid4())
        user_id = f"rule-evaluator-{session_id}"
        session_service = self._session_service(
            DatabaseSessionService,
            InMemorySessionService,
        )
        session = await session_service.create_session(
            app_name=self.settings.adk_app_name,
            user_id=user_id,
            session_id=session_id,
        )
        runner = Runner(
            agent=agent,
            app_name=self.settings.adk_app_name,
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
            events = runner.run_async(
                user_id=user_id,
                session_id=session.id,
                new_message=message,
            )
            async for event in events:
                trace.event_count += 1
                is_final = bool(event.is_final_response())
                if is_final:
                    trace.final_response_seen = True
                    content = getattr(event, "content", None)
                    parts = getattr(content, "parts", None) or []
                    final_text = "".join(
                        str(getattr(part, "text", "") or "") for part in parts
                    ).strip()
            trace.tool_calls = tool_audit
            if not final_text:
                raise RuntimeError("ADK agent completed without a final text response")
            return AdkStageResult(text=final_text, trace=trace)
        except Exception as exc:
            trace.error = str(exc)
            trace.tool_calls = tool_audit
            raise
