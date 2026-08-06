from __future__ import annotations

from collections.abc import Iterable
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.authority import get_authority_config, resolve_authority_config_key
from app.core.config import get_settings
from app.core.enums import (
    EvaluationStatus,
    ResultDisposition,
    RuleCapability,
    RunMode,
    RunStatus,
    TargetScope,
)
from app.db.models import Document, DocumentRevision, DocumentType, RuleResult, RuleRun
from app.domain.embeddings import build_embedding_provider
from app.domain.evaluators import RuleEvaluationContext, registry
from app.domain.repositories.rule_repository import (
    ApplicableRuleBinding,
    get_applicable_rule_bindings,
    get_document_type,
)
from app.domain.schemas.checklist import (
    ChecklistSummary,
    DraftChecklistRequest,
    EvaluationArtifacts,
    RunChecklistRequest,
    RuleResultRead,
    RuleRunRead,
    SourceChunk,
)
from app.domain.schemas.document import DocumentContent, DocumentSection, ParseWarning
from app.domain.schemas.knowledge import KnowledgeSearchRequest, SearchFilters
from app.domain.services.document_parser import parse_document_markdown
from app.domain.services.draft_context import DraftContextService, DraftExecutionContext
from app.domain.services.fingerprints import result_fingerprint
from app.domain.services.knowledge_search import KnowledgeSearchService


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
    """Executes business rules against stored drafts or temporary candidate Markdown.

    Public API routes call :meth:`run_for_draft`. Writer, remediation, and
    autocomplete workflows call :meth:`run_candidate` so their temporary output
    can be validated using the same draft-owned rules and grounding registrations.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.settings = get_settings()

    async def run_for_draft(
        self,
        draft_id: UUID,
        request: DraftChecklistRequest,
    ) -> RuleRunRead:
        context = await DraftContextService(self.session).load(
            draft_id, revision_id=request.revision_id
        )
        internal = RunChecklistRequest(
            document_revision_id=context.revision.id,
            run_mode=request.run_mode,
            target_heading_paths=request.target_heading_paths,
            target_section_types=request.target_section_types,
            cursor_line=request.cursor_line,
            include_document_rules=request.include_document_rules,
        )
        return await self._run_resolved(
            request=internal,
            draft_id=context.draft.id,
            document_revision_id=context.revision.id,
            document_type=context.draft.document_type,
            document_level=context.document_level,
            content=context.document,
            draft_context=context,
        )

    async def run_candidate(
        self,
        *,
        draft_id: UUID,
        markdown: str,
        run_mode: RunMode,
        revision_id: UUID | None = None,
        target_heading_paths: list[list[str]] | None = None,
        target_section_types: list[str] | None = None,
        cursor_line: int | None = None,
        include_document_rules: bool = False,
        document_facts: dict[str, Any] | None = None,
    ) -> RuleRunRead:
        """Validate unsaved candidate Markdown using context registered to a draft."""

        context = await DraftContextService(self.session).load(
            draft_id, revision_id=revision_id
        )
        content = await parse_document_markdown(
            self.session,
            markdown,
            metadata=context.draft.metadata_json,
        )
        request = RunChecklistRequest(
            document_type_key=context.document_type_key,
            document_level=context.document_level,
            markdown=markdown,
            run_mode=run_mode,
            target_heading_paths=target_heading_paths or [],
            target_section_types=target_section_types or [],
            cursor_line=cursor_line,
            include_document_rules=include_document_rules,
            artifacts=EvaluationArtifacts(document_facts=document_facts or {}),
        )
        return await self._run_resolved(
            request=request,
            draft_id=context.draft.id,
            document_revision_id=context.revision.id,
            document_type=context.draft.document_type,
            document_level=context.document_level,
            content=content,
            draft_context=context,
        )

    async def run(self, request: RunChecklistRequest) -> RuleRunRead:
        """Legacy/internal execution method retained for tests and migrations.

        Frontends should use the draft-scoped checklist endpoint instead.
        """

        draft_id, revision_id, document_type, level, content = await self._resolve_input(
            request
        )
        draft_context = None
        if draft_id is not None:
            draft_context = await DraftContextService(self.session).load(
                draft_id, revision_id=revision_id
            )
        return await self._run_resolved(
            request=request,
            draft_id=draft_id,
            document_revision_id=revision_id,
            document_type=document_type,
            document_level=level,
            content=content,
            draft_context=draft_context,
        )

    async def _run_resolved(
        self,
        *,
        request: RunChecklistRequest,
        draft_id: UUID | None,
        document_revision_id: UUID | None,
        document_type: DocumentType,
        document_level: str,
        content: DocumentContent,
        draft_context: DraftExecutionContext | None,
    ) -> RuleRunRead:
        authority_key = resolve_authority_config_key(
            document_type_key=document_type.key,
            document_level=document_level,
            default_key=document_type.default_authority_config_key,
        )
        authority_config = get_authority_config(authority_key)
        run = RuleRun(
            document_id=draft_id,
            document_revision_id=document_revision_id,
            document_type_id=document_type.id,
            document_level=document_level,
            run_mode=request.run_mode.value,
            status=RunStatus.RUNNING.value,
            target_selectors=self._selector_snapshot(request),
            input_snapshot=content.model_dump(mode="json"),
            rule_snapshot=[],
            summary_json={},
            authority_config_key=authority_key,
        )
        self.session.add(run)
        await self.session.flush()

        try:
            bindings = await get_applicable_rule_bindings(
                self.session,
                document_type_key=document_type.key,
                section_type_keys=content.section_type_keys(),
                capability=MODE_CAPABILITY[request.run_mode],
            )
            tasks = list(self._build_tasks(bindings, content, request))
            results: list[RuleResult] = []
            snapshots: dict[str, dict] = {}
            statuses: list[EvaluationStatus] = []
            blocking_failures = 0

            for binding, section in tasks:
                artifacts = await self._task_artifacts(
                    request=request,
                    binding=binding,
                    section=section,
                    content=content,
                    draft_context=draft_context,
                )
                evaluator = registry.get(binding.definition.evaluation.handler)
                target_id = section.internal_id if section else None
                if evaluator is None:
                    outcome_status = EvaluationStatus.ERROR
                    message = (
                        "No evaluator is registered for "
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
                            artifacts=artifacts.model_dump(mode="json"),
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
                    section_id=section.internal_id if section else None,
                    section_type_key=section.section_type_key if section else None,
                    section_heading=section.heading if section else None,
                    section_path_json=section.heading_path if section else [],
                    section_start_line=section.start_line if section else None,
                    section_end_line=section.end_line if section else None,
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

    async def _task_artifacts(
        self,
        *,
        request: RunChecklistRequest,
        binding: ApplicableRuleBinding,
        section: DocumentSection | None,
        content: DocumentContent,
        draft_context: DraftExecutionContext | None,
    ) -> EvaluationArtifacts:
        supplied = request.artifacts
        source_chunks = list(supplied.source_chunks)
        facts = dict(supplied.document_facts)
        prior_results = list(supplied.prior_rule_results)
        if draft_context is None:
            return EvaluationArtifacts(
                source_chunks=source_chunks,
                document_facts=facts,
                prior_rule_results=prior_results,
            )

        facts.update(
            {
                "draft_id": str(draft_context.draft.id),
                "revision_id": str(draft_context.revision.id),
                "draft_metadata": draft_context.draft.metadata_json or {},
                "registered_source_ids": [str(item) for item in draft_context.source_ids],
                "draft_materials": [item.model_dump(mode="json") for item in draft_context.materials],
            }
        )
        needs_retrieval = bool(
            binding.definition.evaluation.agent
            or binding.definition.evaluation.require_evidence
            or binding.definition.evaluation.handler
            in {"semantic_rubric_v1", "grounded_claim_v1", "cross_section_consistency_v1"}
        )
        if not source_chunks and draft_context.source_ids and needs_retrieval:
            target_text = section.content_markdown if section else content.markdown[:5000]
            query = " ".join(
                part
                for part in (
                    binding.rule.name,
                    binding.rule.description,
                    target_text[:2500],
                )
                if part
            )
            service = KnowledgeSearchService(
                self.session,
                self.settings,
                build_embedding_provider(self.settings),
            )
            response = await service.search(
                KnowledgeSearchRequest(
                    query=query,
                    document_type_key=draft_context.document_type_key,
                    document_level=draft_context.document_level,
                    filters=SearchFilters(source_ids=draft_context.source_ids),
                    max_results=min(10, self.settings.writer_max_search_results_per_query),
                    use_semantic=True,
                    include_related_sources=True,
                )
            )
            source_chunks = [
                SourceChunk(
                    source_id=str(hit.source_id),
                    chunk_id=str(hit.chunk_id),
                    text=hit.text,
                    title=hit.title,
                    authority_class=hit.authority_class,
                    location={"heading_path": hit.heading_path, **hit.location},
                    metadata={
                        "source_key": hit.source_key,
                        "source_version": hit.source_version,
                        "combined_score": hit.combined_score,
                        **hit.metadata,
                    },
                )
                for hit in response.hits
            ]
            facts["grounding_search_warnings"] = response.warnings
        return EvaluationArtifacts(
            source_chunks=source_chunks,
            document_facts=facts,
            prior_rule_results=prior_results,
        )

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
        self,
        request: RunChecklistRequest,
    ) -> tuple[UUID | None, UUID | None, DocumentType, str, DocumentContent]:
        if request.document_revision_id is not None:
            statement = (
                select(DocumentRevision)
                .options(
                    selectinload(DocumentRevision.document).selectinload(
                        Document.document_type
                    )
                )
                .where(DocumentRevision.id == request.document_revision_id)
            )
            revision = await self.session.scalar(statement)
            if revision is None:
                raise ValueError("Document revision not found")
            content = await parse_document_markdown(
                self.session,
                revision.raw_markdown or "",
                metadata=revision.document.metadata_json,
            )
            return (
                revision.document_id,
                revision.id,
                revision.document.document_type,
                revision.document.document_level,
                content,
            )

        assert request.document_type_key is not None
        assert request.document_level is not None
        assert request.markdown is not None
        document_type = await get_document_type(self.session, request.document_type_key)
        if document_type is None:
            raise ValueError(f"Unknown document type: {request.document_type_key}")
        content = await parse_document_markdown(self.session, request.markdown)
        return None, None, document_type, request.document_level, content

    def _build_tasks(
        self,
        bindings: Iterable[ApplicableRuleBinding],
        content: DocumentContent,
        request: RunChecklistRequest,
    ) -> Iterable[tuple[ApplicableRuleBinding, DocumentSection | None]]:
        selected_paths = {tuple(path) for path in request.target_heading_paths}
        selected_types = set(request.target_section_types)
        cursor_section = self._mapped_section_at_line(content, request.cursor_line)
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
            for section in content.mapped_sections():
                if section.section_type_key != binding.section_type_key:
                    continue
                if selected_paths and tuple(section.heading_path) not in selected_paths:
                    continue
                if selected_types and section.section_type_key not in selected_types:
                    continue
                if cursor_section and section.internal_id != cursor_section.internal_id:
                    continue
                yield binding, section

    @staticmethod
    def _mapped_section_at_line(
        content: DocumentContent,
        line: int | None,
    ) -> DocumentSection | None:
        if line is None:
            return None
        candidates = [
            section
            for section in content.mapped_sections()
            if section.start_line <= line <= max(section.start_line, section.end_line)
        ]
        return max(candidates, key=lambda section: section.heading_level, default=None)

    @staticmethod
    def _selector_snapshot(request: RunChecklistRequest) -> list[dict]:
        selectors: list[dict] = []
        selectors.extend(
            {"type": "heading_path", "value": path}
            for path in request.target_heading_paths
        )
        selectors.extend(
            {"type": "section_type", "value": section_type}
            for section_type in request.target_section_types
        )
        if request.cursor_line is not None:
            selectors.append({"type": "cursor_line", "value": request.cursor_line})
        return selectors

    @staticmethod
    def _to_read_model(
        *,
        run: RuleRun,
        document_type_key: str,
        results: Iterable[RuleResult],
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
                section_internal_id=result.section_id,
                section_type_key=result.section_type_key,
                section_heading=result.section_heading,
                section_path=result.section_path_json or [],
                section_start_line=result.section_start_line,
                section_end_line=result.section_end_line,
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
        warnings = [
            ParseWarning.model_validate(item)
            for item in (run.input_snapshot or {}).get("parse_warnings", [])
        ]
        return RuleRunRead(
            id=run.id,
            draft_id=run.document_id,
            status=RunStatus(run.status),
            run_mode=RunMode(run.run_mode),
            document_revision_id=run.document_revision_id,
            document_type_key=document_type_key,
            document_level=run.document_level,
            authority_config_key=run.authority_config_key,
            parse_warnings=warnings,
            summary=ChecklistSummary.model_validate(run.summary_json or {}),
            results=result_models,
        )
