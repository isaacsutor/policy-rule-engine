import hashlib
import json
from pydantic import ValidationError

from app.core.config import Settings
from app.core.enums import EvaluationStatus
from app.domain.evaluators.base import RuleEvaluationContext
from app.domain.schemas.checklist import EvaluationOutcome
from app.integrations.google_adk.prompts import (
    CROSS_SECTION_INSTRUCTION,
    EVIDENCE_COLLECTOR_INSTRUCTION,
    GROUNDED_JUDGE_INSTRUCTION,
    SEMANTIC_RUBRIC_INSTRUCTION,
)
from app.integrations.google_adk.runtime import (
    AdkSemanticRuntime,
    AdkUnavailableError,
    GoogleAdkRuntime,
)
from app.integrations.google_adk.schemas import (
    AgentEvaluationResult,
    AgentStageTrace,
    SemanticEvaluationPacket,
)
from app.integrations.google_adk.tools import EvaluationToolset


DEFAULT_AGENT_BY_EVALUATOR = {
    "semantic_rubric_v1": "semantic_rule_judge",
    "grounded_claim_v1": "grounded_claim_workflow",
    "cross_section_consistency_v1": "cross_section_judge",
}

SUPPORTED_AGENT_KEYS = set(DEFAULT_AGENT_BY_EVALUATOR.values())


class GoogleAdkSemanticEvaluationProvider:
    """Executes semantic rule checks using explicit Google ADK workflows."""

    name = "google_adk"

    def __init__(
        self,
        settings: Settings,
        runtime: AdkSemanticRuntime | None = None,
    ) -> None:
        self.settings = settings
        self.runtime = runtime or GoogleAdkRuntime(settings)

    async def evaluate(
        self,
        evaluator_key: str,
        context: RuleEvaluationContext,
    ) -> EvaluationOutcome:
        packet = SemanticEvaluationPacket.from_context(evaluator_key, context)
        agent_config = context.rule.evaluation.agent
        agent_key = (
            agent_config.agent_key
            if agent_config and agent_config.agent_key
            else DEFAULT_AGENT_BY_EVALUATOR.get(evaluator_key)
        )
        if agent_key not in SUPPORTED_AGENT_KEYS:
            return EvaluationOutcome(
                status=EvaluationStatus.ERROR,
                message=f"Unsupported ADK agent key: {agent_key!r}.",
                metadata={
                    "semantic_provider": self.name,
                    "evaluator_key": evaluator_key,
                    "agent_key": agent_key,
                },
            )

        if evaluator_key == "grounded_claim_v1" and not packet.source_chunks:
            return EvaluationOutcome(
                status=EvaluationStatus.NEEDS_REVIEW,
                message="No authoritative source chunks were supplied for grounded evaluation.",
                confidence=1.0,
                metadata={
                    "semantic_provider": self.name,
                    "evaluator_key": evaluator_key,
                    "agent_key": agent_key,
                    "missing_artifact": "source_chunks",
                },
            )

        try:
            if agent_key == "grounded_claim_workflow":
                use_evidence_agent = (
                    agent_config.use_evidence_agent
                    if agent_config and agent_config.use_evidence_agent is not None
                    else True
                )
                if use_evidence_agent:
                    result, traces = await self._run_grounded(packet)
                else:
                    result, traces = await self._run_direct_judge(
                        packet=packet,
                        stage="grounded_claim_judge",
                        agent_name="grounded_claim_judge",
                        instruction=GROUNDED_JUDGE_INSTRUCTION,
                    )
            elif agent_key == "cross_section_judge":
                result, traces = await self._run_direct_judge(
                    packet=packet,
                    stage="cross_section_judge",
                    agent_name="cross_section_consistency_judge",
                    instruction=CROSS_SECTION_INSTRUCTION,
                )
            else:
                result, traces = await self._run_direct_judge(
                    packet=packet,
                    stage="semantic_rule_judge",
                    agent_name="semantic_rule_judge",
                    instruction=SEMANTIC_RUBRIC_INSTRUCTION,
                )
        except AdkUnavailableError as exc:
            return EvaluationOutcome(
                status=EvaluationStatus.NOT_EVALUATED,
                message=str(exc),
                metadata={
                    "semantic_provider": self.name,
                    "evaluator_key": evaluator_key,
                    "agent_key": agent_key,
                    "provider_unavailable": True,
                },
            )
        except ValidationError as exc:
            return EvaluationOutcome(
                status=EvaluationStatus.ERROR,
                message="ADK returned a response that did not match the evaluation schema.",
                metadata={
                    "semantic_provider": self.name,
                    "evaluator_key": evaluator_key,
                    "agent_key": agent_key,
                    "validation_errors": exc.errors(include_input=False),
                },
            )
        except Exception as exc:
            return EvaluationOutcome(
                status=EvaluationStatus.ERROR,
                message=f"ADK semantic evaluation failed: {exc}",
                metadata={
                    "semantic_provider": self.name,
                    "evaluator_key": evaluator_key,
                    "agent_key": agent_key,
                },
            )

        outcome = self._normalize_result(result, context)
        outcome.metadata.update(
            {
                "semantic_provider": self.name,
                "model": self.runtime.model_name,
                "evaluator_key": evaluator_key,
                "agent_key": agent_key,
                "evaluation_id": packet.evaluation_id,
                "stages": [trace.model_dump(mode="json") for trace in traces],
            }
        )
        return outcome

    async def _run_direct_judge(
        self,
        *,
        packet: SemanticEvaluationPacket,
        stage: str,
        agent_name: str,
        instruction: str,
    ) -> tuple[AgentEvaluationResult, list[AgentStageTrace]]:
        stage_result = await self.runtime.run_judge(
            stage=stage,
            agent_name=agent_name,
            instruction=instruction,
            payload={"evaluation": packet.model_dump(mode="json")},
        )
        return AgentEvaluationResult.model_validate_json(stage_result.text), [
            stage_result.trace
        ]

    async def _run_grounded(
        self,
        packet: SemanticEvaluationPacket,
    ) -> tuple[AgentEvaluationResult, list[AgentStageTrace]]:
        toolset = EvaluationToolset(packet)
        collector_payload = {
            "evaluation": packet.model_dump(
                mode="json",
                exclude={"source_chunks"},
            ),
            "available_source_chunk_count": len(packet.source_chunks),
        }
        evidence_stage = await self.runtime.run_evidence_collector(
            stage="grounded_evidence_collection",
            agent_name="grounded_evidence_collector",
            instruction=EVIDENCE_COLLECTOR_INSTRUCTION,
            payload=collector_payload,
            toolset=toolset,
        )
        judge_stage = await self.runtime.run_judge(
            stage="grounded_claim_judge",
            agent_name="grounded_claim_judge",
            instruction=GROUNDED_JUDGE_INSTRUCTION,
            payload={
                "evaluation": packet.model_dump(mode="json"),
                "evidence_collector_output": evidence_stage.text,
            },
        )
        result = AgentEvaluationResult.model_validate_json(judge_stage.text)
        judge_stage.trace.tool_calls.extend(evidence_stage.trace.tool_calls)
        return result, [evidence_stage.trace, judge_stage.trace]

    @staticmethod
    def _response_hash(result: AgentEvaluationResult) -> str:
        payload = json.dumps(
            result.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _normalize_result(
        self,
        result: AgentEvaluationResult,
        context: RuleEvaluationContext,
    ) -> EvaluationOutcome:
        status = result.evaluation_status()
        message = result.message
        confidence = result.confidence
        evaluation = context.rule.evaluation

        review_threshold = evaluation.needs_review_threshold
        pass_threshold = evaluation.pass_threshold

        if review_threshold is not None and confidence < review_threshold:
            status = EvaluationStatus.NEEDS_REVIEW
            message = (
                f"{message} The model confidence was below the rule's review threshold."
            )
        elif (
            status == EvaluationStatus.PASS
            and pass_threshold is not None
            and confidence < pass_threshold
        ):
            status = EvaluationStatus.NEEDS_REVIEW
            message = (
                f"{message} The model confidence was below the rule's pass threshold."
            )

        if (
            evaluation.require_evidence
            and status in {EvaluationStatus.PASS, EvaluationStatus.FAIL}
            and not result.evidence
        ):
            status = EvaluationStatus.NEEDS_REVIEW
            message = (
                f"{message} The rule requires evidence, but the agent returned none."
            )

        return EvaluationOutcome(
            status=status,
            message=message,
            confidence=confidence,
            evidence=result.evidence,
            suggested_actions=result.suggested_actions,
            metadata={
                "reason_code": result.reason_code,
                "structured_response_sha256": self._response_hash(result),
            },
        )
