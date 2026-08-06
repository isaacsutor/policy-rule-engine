from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.authority import get_authority_config, resolve_authority_config_key
from app.core.enums import (
    EvaluationStatus,
    ResultDisposition,
    RuleCapability,
    RunMode,
    RunStatus,
    TargetScope,
)
from app.db.models import (
    Document,
    DocumentRevision,
    DocumentType,
    RuleResult,
    RuleRun,
)
from app.domain.evaluators import RuleEvaluationContext, registry
from app.domain.repositories.rule_repository import (
    ApplicableRuleBinding,
    get_applicable_rule_bindings,
    get_document_type,
)
from app.domain.schemas.checklist import (
    ChecklistSummary,
    RunChecklistRequest,
    RuleResultRead,
    RuleRunRead,
)
from app.domain.schemas.document import DocumentContent, DocumentSection
from app.domain.services.fingerprints import result_fingerprint


MODE_CAPABILITY: dict[RunMode, RuleCapability] = {
    RunMode.FULL: RuleCapability.REVIEW,
    RunMode.SECTION: RuleCapability.REVIEW,
    RunMode.INCREMENTAL: RuleCapability.REVIEW,
    RunMode.DRAFT_VALIDATION: RuleCapability.DRAFT,
    RunMode.SUGGESTION_VALIDATION: RuleCapability.SUGGEST,
    RunMode.AUTOCOMPLETE: RuleCapability.AUTOCOMPLETE,
    RunMode.RELEASE_GATE: RuleCapability.REVIEW,
}


class ChecklistRunner:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def run(self, request: RunChecklistRequest) -> RuleRunRead:
        (
            document_revision_id,
            document_type,
            document_level,
            content,
        ) = await self._resolve_input(request)
        authority_key = resolve_authority_config_key(
            document_type_key=document_type.key,
            document_level=document_level,
            default_key=document_type.default_authority_config_key,
        )
        authority_config = get_authority_config(authority_key)
        run = RuleRun(
            document_revision_id=document_revision_id,
            document_type_id=document_type.id,
            document_level=document_level,
            run_mode=request.run_mode.value,
            status=RunStatus.RUNNING.value,
            target_section_ids=request.target_section_ids,
            input_snapshot=content.model_dump(mode="json"),
            rule_snapshot=[],
            summary_json={},
            authority_config_key=authority_key,
        )
        self.session.add(run)
        await self.session.flush()

        try:
            capability = MODE_CAPABILITY[request.run_mode]
            bindings = await get_applicable_rule_bindings(
                self.session,
                document_type_key=document_type.key,
                section_type_keys=content.section_type_keys(),
                capability=capability,
            )
            tasks = list(self._build_tasks(bindings, content, request))
            results: list[RuleResult] = []
            snapshots: dict[str, dict] = {}
            statuses: list[EvaluationStatus] = []
            blocking_failures = 0

            for binding, section in tasks:
                evaluator = registry.get(binding.definition.evaluation.handler)
                target_id = section.id if section else None
                if evaluator is None:
                    outcome_status = EvaluationStatus.ERROR
                    message = (
                        f"No evaluator is registered for "
                        f"'{binding.definition.evaluation.handler}'."
                    )
                    confidence = None
                    evidence: list[dict] = []
                    suggestions: list[dict] = []
                    evaluator_metadata = {"missing_evaluator": True}
                else:
                    outcome = await evaluator.evaluate(
                        RuleEvaluationContext(
                            rule=binding.definition,
                            document_type_key=document_type.key,
                            document_level=document_level,
                            target_scope=TargetScope(binding.applicability.target_scope),
                            content=content,
                            section=section,
                            authority_config=authority_config,
                            run_mode=request.run_mode,
                        )
                    )
                    outcome_status = outcome.status
                    message = outcome.message
                    confidence = outcome.confidence
                    evidence = [item.model_dump(mode="json") for item in outcome.evidence]
                    suggestions = [
                        item.model_dump(mode="json") for item in outcome.suggested_actions
                    ]
                    evaluator_metadata = outcome.metadata

                fingerprint = result_fingerprint(
                    rule_key=binding.rule.rule_key,
                    rule_version=binding.rule.version,
                    target_id=target_id,
                    message=message,
                )
                result = RuleResult(
                    rule_run_id=run.id,
                    business_rule_id=binding.rule.id,
                    rule_key=binding.rule.rule_key,
                    rule_version=binding.rule.version,
                    rule_name=binding.rule.name,
                    category=binding.rule.category,
                    blocking=binding.rule.blocking,
                    target_scope=binding.applicability.target_scope,
                    target_id=target_id,
                    section_id=section.id if section else None,
                    section_type_key=section.section_type_key if section else None,
                    evaluation_status=outcome_status.value,
                    disposition=ResultDisposition.OPEN.value,
                    severity=binding.rule.severity,
                    confidence=confidence,
                    message=message,
                    evidence_json=evidence,
                    suggested_actions_json=suggestions,
                    evaluator_metadata_json=evaluator_metadata,
                    fingerprint=fingerprint,
                )
                self.session.add(result)
                results.append(result)
                statuses.append(outcome_status)
                if binding.rule.blocking and outcome_status == EvaluationStatus.FAIL:
                    blocking_failures += 1
                snapshot_key = f"{binding.rule.id}:{binding.applicability.id}"
                snapshots[snapshot_key] = {
                    "rule_id": snapshot_key,
                    "rule_key": binding.rule.rule_key,
                    "version": binding.rule.version,
                    "checksum": binding.rule.checksum,
                    "applicability_id": str(binding.applicability.id),
                    "target_scope": binding.applicability.target_scope,
                    "section_type_key": binding.section_type_key,
                }

            summary = ChecklistSummary.from_statuses(statuses, blocking_failures)
            run.rule_snapshot = list(snapshots.values())
            run.summary_json = summary.model_dump(mode="json")
            run.status = RunStatus.COMPLETED.value
            await self.session.commit()
            return self._to_read_model(
                run=run,
                document_type_key=document_type.key,
                results=results,
            )
        except Exception as exc:
            run.status = RunStatus.FAILED.value
            run.error_message = str(exc)
            await self.session.commit()
            raise

    async def get(self, run_id: UUID) -> RuleRunRead | None:
        statement = (
            select(RuleRun)
            .options(selectinload(RuleRun.results), selectinload(RuleRun.document_type))
            .where(RuleRun.id == run_id)
        )
        run = await self.session.scalar(statement)
        if run is None:
            return None
        return self._to_read_model(
            run=run,
            document_type_key=run.document_type.key,
            results=run.results,
        )

    async def _resolve_input(
        self, request: RunChecklistRequest
    ) -> tuple[UUID | None, DocumentType, str, DocumentContent]:
        if request.document_revision_id is not None:
            statement = (
                select(DocumentRevision)
                .options(
                    selectinload(DocumentRevision.document).selectinload(Document.document_type)
                )
                .where(DocumentRevision.id == request.document_revision_id)
            )
            revision = await self.session.scalar(statement)
            if revision is None:
                raise ValueError("Document revision not found")
            return (
                revision.id,
                revision.document.document_type,
                revision.document.document_level,
                DocumentContent.model_validate(revision.content_json),
            )

        assert request.document_type_key is not None
        assert request.document_level is not None
        assert request.content is not None
        document_type = await get_document_type(self.session, request.document_type_key)
        if document_type is None:
            raise ValueError(f"Unknown document type: {request.document_type_key}")
        return None, document_type, request.document_level, request.content

    def _build_tasks(
        self,
        bindings: Iterable[ApplicableRuleBinding],
        content: DocumentContent,
        request: RunChecklistRequest,
    ) -> Iterable[tuple[ApplicableRuleBinding, DocumentSection | None]]:
        selected_ids = set(request.target_section_ids)
        document_rules_allowed = request.run_mode in {
            RunMode.FULL,
            RunMode.INCREMENTAL,
            RunMode.RELEASE_GATE,
            RunMode.DRAFT_VALIDATION,
            RunMode.SUGGESTION_VALIDATION,
        } or request.include_document_rules

        for binding in bindings:
            scope = TargetScope(binding.applicability.target_scope)
            if scope == TargetScope.DOCUMENT:
                if document_rules_allowed:
                    yield binding, None
                continue

            for section in content.sections_or_markdown_sections():
                if section.section_type_key != binding.section_type_key:
                    continue
                if selected_ids and section.id not in selected_ids:
                    continue
                yield binding, section

    @staticmethod
    def _to_read_model(
        *, run: RuleRun, document_type_key: str, results: Iterable[RuleResult]
    ) -> RuleRunRead:
        result_models = [
            RuleResultRead(
                id=result.id,
                rule_key=result.rule_key,
                rule_version=result.rule_version,
                rule_name=result.rule_name,
                category=result.category,
                blocking=result.blocking,
                target_scope=TargetScope(result.target_scope),
                target_id=result.target_id,
                section_id=result.section_id,
                section_type_key=result.section_type_key,
                evaluation_status=EvaluationStatus(result.evaluation_status),
                disposition=ResultDisposition(result.disposition),
                severity=result.severity,
                confidence=result.confidence,
                message=result.message,
                evidence=result.evidence_json,
                suggested_actions=result.suggested_actions_json,
                fingerprint=result.fingerprint,
            )
            for result in results
        ]
        return RuleRunRead(
            id=run.id,
            status=RunStatus(run.status),
            run_mode=RunMode(run.run_mode),
            document_revision_id=run.document_revision_id,
            document_type_key=document_type_key,
            document_level=run.document_level,
            authority_config_key=run.authority_config_key,
            summary=ChecklistSummary.model_validate(run.summary_json or {}),
            results=result_models,
        )
