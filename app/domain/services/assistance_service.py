from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.authority import get_authority_config, resolve_authority_config_key
from app.core.config import Settings
from app.core.enums import (
    AssistanceStatus,
    AssistanceType,
    EvaluationStatus,
    ResultDisposition,
    ResearchScope,
    RuleCapability,
    RunMode,
    RunStatus,
)
from app.db.models import AssistanceRun, RuleResult, RuleRun
from app.domain.assistance import (
    AssistanceProvider,
    AutocompleteExecutionContext,
    RemediationExecutionContext,
)
from app.domain.embeddings import build_embedding_provider
from app.domain.repositories.rule_repository import (
    get_applicable_rule_bindings,
    get_document_type,
)
from app.domain.schemas.assistance import (
    AutocompleteRequest,
    DraftAutocompleteRequest,
    AutocompleteResult,
    DraftRemediationRequest,
    RemediationFinding,
    RemediationRequest,
    RemediationResult,
)
from app.domain.schemas.checklist import (
    EvaluationArtifacts,
    RuleResultRead,
    RunChecklistRequest,
    SourceChunk,
)
from app.domain.schemas.document import DocumentContent, DocumentSection
from app.domain.schemas.knowledge import (
    DefinitionCandidate,
    DefinitionSearchRequest,
    KnowledgeSearchHit,
    KnowledgeSearchRequest,
    SearchFilters,
)
from app.domain.services.checklist_runner import ChecklistRunner
from app.domain.services.document_parser import parse_document_markdown
from app.domain.services.draft_context import DraftContextService
from app.domain.services.knowledge_search import KnowledgeSearchService
from app.domain.services.markdown_patch import apply_markdown_patches
from app.domain.repositories.draft_repository import DraftRepository
from app.domain.services.rule_contract import (
    compile_checklist_result_contract,
    compile_rule_contract,
)

_TOKEN_RE = re.compile(r"[A-Za-z0-9_\-]+")
_BAD_VALIDATION_STATUSES = {
    EvaluationStatus.FAIL,
    EvaluationStatus.NEEDS_REVIEW,
    EvaluationStatus.NOT_EVALUATED,
    EvaluationStatus.ERROR,
}


def _source_chunks(hits: list[KnowledgeSearchHit]) -> list[SourceChunk]:
    return [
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
        for hit in hits
    ]


def _section_at_offset(
    content: DocumentContent,
    offset: int,
) -> DocumentSection | None:
    candidates = [
        section
        for section in content.sections
        if section.start_offset <= offset <= max(section.start_offset, section.end_offset)
    ]
    return max(candidates, key=lambda item: item.heading_level, default=None)


def _line_at_offset(markdown: str, offset: int) -> int:
    return markdown.count("\n", 0, offset) + 1


def _material_context(
    materials: list[Any],
    query: str,
    *,
    max_results: int = 4,
) -> list[dict[str, Any]]:
    tokens = {token.casefold() for token in _TOKEN_RE.findall(query) if len(token) > 2}
    scored: list[tuple[int, str, Any]] = []
    for material in materials:
        content_tokens = {
            token.casefold()
            for token in _TOKEN_RE.findall(f"{material.title}\n{material.content}")
            if len(token) > 2
        }
        scored.append((-len(tokens & content_tokens), material.material_id, material))
    scored.sort(key=lambda item: item[:2])
    return [
        {
            "material_id": item.material_id,
            "title": item.title,
            "material_kind": item.material_kind,
            "authority_class": item.authority_class,
            "content": item.content[:8000],
            "metadata": item.metadata,
        }
        for _, _, item in scored[:max_results]
    ]


def _finding_from_read(result: RuleResultRead) -> RemediationFinding:
    return RemediationFinding(
        result_id=result.id,
        rule_key=result.rule_key,
        rule_version=result.rule_version,
        rule_name=result.rule_name,
        category=result.category,
        blocking=result.blocking,
        severity=result.severity,
        evaluation_status=result.evaluation_status,
        message=result.message,
        section_type_key=result.section_type_key,
        section_heading=result.section_heading,
        section_path=result.section_path,
        section_start_line=result.section_start_line,
        section_end_line=result.section_end_line,
        evidence=result.evidence,
        suggested_actions=result.suggested_actions,
    )


def _changed_ratio(original: str, revised: str) -> float:
    ratio = 1.0 - SequenceMatcher(a=original, b=revised, autojunk=False).ratio()
    return round(max(0.0, min(1.0, ratio)), 6)


class AutocompleteService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        provider: AssistanceProvider,
    ) -> None:
        self.session = session
        self.settings = settings
        self.provider = provider

    async def complete_for_draft(
        self,
        draft_id: UUID,
        action: DraftAutocompleteRequest,
    ) -> AutocompleteResult:
        context = await DraftContextService(self.session).load(
            draft_id, revision_id=action.revision_id
        )
        request = AutocompleteRequest(
            document_type_key=context.document_type_key,
            document_level=context.document_level,
            markdown=context.document.markdown,
            cursor_offset=action.cursor_offset,
            selection_start=action.selection_start,
            selection_end=action.selection_end,
            instruction=action.instruction,
            source_ids=context.source_ids,
            materials=context.materials,
            research_scope=ResearchScope.BOTH,
            max_completion_characters=action.max_completion_characters,
            validate_result=action.validate_result,
            persist_run=action.persist_run,
        )
        return await self.complete(
            request, draft_id=draft_id, revision_id=context.revision.id
        )

    async def complete(
        self,
        request: AutocompleteRequest,
        *,
        draft_id: UUID | None = None,
        revision_id: UUID | None = None,
    ) -> AutocompleteResult:
        document_type = await get_document_type(self.session, request.document_type_key)
        if document_type is None:
            raise ValueError(f"Unknown document type: {request.document_type_key}")
        authority_key = resolve_authority_config_key(
            document_type_key=request.document_type_key,
            document_level=request.document_level,
            default_key=document_type.default_authority_config_key,
        )
        authority = get_authority_config(authority_key)
        document = await parse_document_markdown(self.session, request.markdown)
        target = _section_at_offset(document, request.cursor_offset)
        target_types = {target.section_type_key} if target and target.section_type_key else set()
        bindings = await get_applicable_rule_bindings(
            self.session,
            document_type_key=request.document_type_key,
            section_type_keys=target_types,
            capability=RuleCapability.AUTOCOMPLETE,
        )
        contract = compile_rule_contract(bindings)

        replace_start = (
            request.selection_start
            if request.selection_start is not None
            else request.cursor_offset
        )
        replace_end = (
            request.selection_end
            if request.selection_end is not None
            else request.cursor_offset
        )
        window = self.settings.autocomplete_context_characters
        prefix = request.markdown[max(0, replace_start - window) : replace_start]
        suffix = request.markdown[
            replace_end : min(len(request.markdown), replace_end + window // 2)
        ]
        query = (
            request.grounding_query
            or request.instruction
            or " ".join((target.heading if target else "", prefix[-800:]))
        ).strip()
        if not query:
            query = target.heading if target else "document continuation"

        search = KnowledgeSearchService(
            self.session,
            self.settings,
            build_embedding_provider(self.settings),
        )
        sources: list[KnowledgeSearchHit] = []
        if request.research_scope.value in {"knowledge_base", "both"} and (
            self.settings.autocomplete_max_source_chunks > 0
        ):
            response = await search.search(
                KnowledgeSearchRequest(
                    query=query,
                    document_type_key=request.document_type_key,
                    document_level=request.document_level,
                    filters=SearchFilters(source_ids=request.source_ids),
                    max_results=self.settings.autocomplete_max_source_chunks,
                    use_semantic=True,
                    include_related_sources=True,
                )
            )
            sources = response.hits

        definitions: list[DefinitionCandidate] = []
        if request.research_scope.value in {"knowledge_base", "both"}:
            definition_terms = request.definition_terms or ([query[:160]] if query else [])
            for term in definition_terms[: self.settings.autocomplete_max_definition_candidates]:
                response = await search.definitions(
                    DefinitionSearchRequest(
                        query=term,
                        source_ids=request.source_ids,
                        document_type_key=request.document_type_key,
                        document_level=request.document_level,
                        exact_term=bool(request.definition_terms),
                        max_results=3,
                        include_conflicting=True,
                    )
                )
                definitions.extend(response.candidates)
        deduped_definitions = {item.id: item for item in definitions}
        definitions = list(deduped_definitions.values())[
            : self.settings.autocomplete_max_definition_candidates
        ]
        provided_materials = (
            _material_context(request.materials, query)
            if request.research_scope.value in {"provided_materials", "both"}
            else []
        )

        run: AssistanceRun | None = None
        if request.persist_run:
            run = AssistanceRun(
                document_id=draft_id,
                document_revision_id=revision_id,
                action_type=AssistanceType.AUTOCOMPLETE.value,
                status=AssistanceStatus.RUNNING.value,
                document_type_key=request.document_type_key,
                document_level=request.document_level,
                authority_config_key=authority_key,
                input_json=request.model_dump(mode="json"),
                plan_json={},
                patches_json=[],
                result_json={},
            )
            self.session.add(run)
            await self.session.flush()

        try:
            output = await self.provider.autocomplete(
                request,
                AutocompleteExecutionContext(
                    document_type_key=request.document_type_key,
                    document_level=request.document_level,
                    authority_config=authority,
                    authority_config_key=authority_key,
                    rule_contract=contract,
                    document=document,
                    target_section=target,
                    prefix=prefix,
                    suffix=suffix,
                    sources=sources,
                    definitions=definitions,
                    provided_materials=provided_materials,
                ),
            )
            warnings: list[str] = []
            completion = output.completion_text
            size_violation = len(completion) > request.max_completion_characters
            if size_violation:
                completion = completion[: request.max_completion_characters]
                warnings.append(
                    "The completion exceeded the requested size, was truncated, and is not "
                    "eligible for automatic offering."
                )
            start = replace_start
            end = replace_end
            preview = request.markdown[:start] + completion + request.markdown[end:]

            validation_run_id: UUID | None = None
            validation_summary = None
            validation_blocking = False
            if request.validate_result:
                if draft_id is not None:
                    checklist = await ChecklistRunner(self.session).run_candidate(
                        draft_id=draft_id,
                        revision_id=revision_id,
                        markdown=preview,
                        run_mode=RunMode.AUTOCOMPLETE,
                        cursor_line=_line_at_offset(preview, start + len(completion)),
                        document_facts={
                            "autocomplete": True,
                            "definitions": [
                                item.model_dump(mode="json") for item in definitions
                            ],
                        },
                    )
                else:
                    checklist = await ChecklistRunner(self.session).run(
                        RunChecklistRequest(
                            document_type_key=request.document_type_key,
                            document_level=request.document_level,
                            markdown=preview,
                            run_mode=RunMode.AUTOCOMPLETE,
                            cursor_line=_line_at_offset(preview, start + len(completion)),
                            artifacts=EvaluationArtifacts(
                                source_chunks=_source_chunks(sources),
                                document_facts={"autocomplete": True},
                            ),
                        )
                    )
                validation_run_id = checklist.id
                validation_summary = checklist.summary
                validation_blocking = any(
                    item.blocking and item.evaluation_status in _BAD_VALIDATION_STATUSES
                    for item in checklist.results
                )

            safe_to_offer = (
                request.validate_result
                and bool(completion.strip())
                and not size_violation
                and not validation_blocking
                and not output.unresolved_questions
            )
            status = (
                AssistanceStatus.COMPLETED
                if safe_to_offer and not output.unresolved_questions
                else AssistanceStatus.BLOCKED
                if validation_blocking
                else AssistanceStatus.NEEDS_REVIEW
            )
            result = AutocompleteResult(
                run_id=run.id if run else None,
                draft_id=draft_id,
                revision_id=revision_id,
                status=status,
                completion_text=completion,
                replace_start_offset=start,
                replace_end_offset=end,
                preview_markdown=preview,
                target_section_type_key=target.section_type_key if target else None,
                target_heading_path=target.heading_path if target else [],
                citations=output.citations,
                sources=sources,
                definitions=definitions,
                validation_run_id=validation_run_id,
                validation_summary=validation_summary,
                safe_to_offer=safe_to_offer,
                warnings=warnings,
                metadata={
                    **output.metadata,
                    "confidence": output.confidence,
                    "unresolved_questions": output.unresolved_questions,
                    "assumptions": output.assumptions,
                    "rule_count": len(contract),
                },
            )
            if run is not None:
                run.status = status.value
                run.output_markdown = preview
                run.validation_run_id = validation_run_id
                run.result_json = result.model_dump(mode="json")
                await self.session.commit()
            return result
        except Exception as exc:
            if run is not None:
                run.status = AssistanceStatus.FAILED.value
                run.error_message = str(exc)
                await self.session.commit()
            raise


class RemediationService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        provider: AssistanceProvider,
    ) -> None:
        self.session = session
        self.settings = settings
        self.provider = provider

    async def _load_source_run(self, run_id: UUID) -> tuple[RuleRun, Any]:
        statement = (
            select(RuleRun)
            .options(
                selectinload(RuleRun.results).selectinload(RuleResult.business_rule),
                selectinload(RuleRun.document_type),
            )
            .where(RuleRun.id == run_id)
        )
        run = await self.session.scalar(statement)
        if run is None:
            raise ValueError("Checklist run not found")
        read = await ChecklistRunner(self.session).get(run_id)
        if read is None:
            raise ValueError("Checklist run not found")
        if read.status != RunStatus.COMPLETED:
            raise ValueError("Only completed checklist runs can be remediated")
        return run, read

    @staticmethod
    def _select_findings(request: RemediationRequest, read: Any) -> list[RemediationFinding]:
        selected_ids = set(request.result_ids)
        statuses = set(request.include_statuses)
        findings = [
            _finding_from_read(item)
            for item in read.results
            if (not selected_ids or item.id in selected_ids)
            and item.evaluation_status in statuses
            and item.disposition in {ResultDisposition.OPEN, ResultDisposition.DEFERRED}
        ]
        if selected_ids:
            found_ids = {item.result_id for item in findings}
            missing = selected_ids - found_ids
            if missing:
                raise ValueError(
                    "Some selected results are unavailable or not in an included status: "
                    + ", ".join(str(item) for item in sorted(missing, key=str))
                )
        return findings

    async def remediate_for_draft(
        self,
        draft_id: UUID,
        action: DraftRemediationRequest,
    ) -> RemediationResult:
        rule_run_id = action.checklist_run_id
        if rule_run_id is None:
            latest = await DraftRepository(self.session).latest_completed_checklist_run(draft_id)
            if latest is None:
                raise ValueError("The draft has no completed checklist run to remediate")
            rule_run_id = latest.id
        source_run = await self.session.get(RuleRun, rule_run_id)
        if source_run is None or source_run.document_id != draft_id:
            raise ValueError("Checklist run does not belong to the requested draft")
        context = await DraftContextService(self.session).load(
            draft_id, revision_id=source_run.document_revision_id
        )
        request = RemediationRequest(
            rule_run_id=rule_run_id,
            result_ids=action.result_ids,
            include_statuses=action.include_statuses,
            user_goal=action.user_goal,
            strategy=action.strategy,
            source_ids=context.source_ids,
            materials=context.materials,
            research_scope=ResearchScope.BOTH,
            validate_result=action.validate_result,
            persist_run=action.persist_run,
            max_repair_iterations=action.max_repair_iterations,
            max_patch_operations=action.max_patch_operations,
        )
        return await self.remediate(
            request, draft_id=draft_id, revision_id=context.revision.id
        )

    async def remediate(
        self,
        request: RemediationRequest,
        *,
        draft_id: UUID | None = None,
        revision_id: UUID | None = None,
    ) -> RemediationResult:
        source_run, source_read = await self._load_source_run(request.rule_run_id)
        document = DocumentContent.model_validate(source_run.input_snapshot)
        findings = self._select_findings(request, source_read)
        if not findings:
            raise ValueError("No eligible checklist findings were selected for remediation")
        if len(findings) > self.settings.remediation_max_findings:
            raise ValueError(
                "The selected remediation set exceeds REMEDIATION_MAX_FINDINGS "
                f"({len(findings)} > {self.settings.remediation_max_findings})."
            )

        document_type_key = source_read.document_type_key
        document_level = source_read.document_level
        document_type = await get_document_type(self.session, document_type_key)
        if document_type is None:
            raise ValueError(f"Unknown document type: {document_type_key}")
        authority_key = resolve_authority_config_key(
            document_type_key=document_type_key,
            document_level=document_level,
            default_key=document_type.default_authority_config_key,
        )
        authority = get_authority_config(authority_key)
        selected_finding_ids = {item.result_id for item in findings}
        selected_db_results = [
            item for item in source_run.results if item.id in selected_finding_ids
        ]
        contract = compile_checklist_result_contract(selected_db_results)
        contract_rule_keys = {item["rule_key"] for item in contract}
        unsupported = [
            item.rule_key for item in findings if item.rule_key not in contract_rule_keys
        ]
        if unsupported:
            raise ValueError(
                "The selected findings include rules that do not support remediation: "
                + ", ".join(sorted(set(unsupported)))
            )
        search = KnowledgeSearchService(
            self.session,
            self.settings,
            build_embedding_provider(self.settings),
        )
        context = RemediationExecutionContext(
            document_type_key=document_type_key,
            document_level=document_level,
            authority_config=authority,
            authority_config_key=authority_key,
            rule_contract=contract,
            document=document,
            findings=findings,
            knowledge_search=search,
        )

        run: AssistanceRun | None = None
        if request.persist_run:
            run = AssistanceRun(
                document_id=draft_id,
                document_revision_id=revision_id,
                action_type=AssistanceType.REMEDIATION.value,
                status=AssistanceStatus.RUNNING.value,
                document_type_key=document_type_key,
                document_level=document_level,
                authority_config_key=authority_key,
                source_rule_run_id=request.rule_run_id,
                input_json=request.model_dump(mode="json"),
                plan_json={},
                patches_json=[],
                result_json={},
            )
            self.session.add(run)
            await self.session.flush()

        try:
            output = await self.provider.remediate(request, context)
            if len(output.patches) > request.max_patch_operations:
                raise ValueError("Remediation agent exceeded max_patch_operations")
            current_markdown = document.markdown
            all_patches = list(output.patches)
            if all_patches:
                current_markdown = apply_markdown_patches(
                    current_markdown, all_patches
                ).markdown
            sources = [
                KnowledgeSearchHit.model_validate(item)
                for item in output.metadata.get("accessed_sources", [])
            ]
            definitions = [
                DefinitionCandidate.model_validate(item)
                for item in output.metadata.get("accessed_definitions", [])
            ]
            citations = list(output.citations)
            unresolved = list(output.unresolved_questions)
            repair_traces: list[dict[str, Any]] = []
            validation = None
            remaining: list[RemediationFinding] = []
            iterations = (
                request.max_repair_iterations
                if request.max_repair_iterations is not None
                else self.settings.remediation_max_repair_iterations
            )

            for iteration in range(iterations + 1):
                if request.validate_result:
                    if draft_id is not None:
                        validation = await ChecklistRunner(self.session).run_candidate(
                            draft_id=draft_id,
                            revision_id=revision_id,
                            markdown=current_markdown,
                            run_mode=RunMode.SUGGESTION_VALIDATION,
                            target_heading_paths=[
                                item.section_path for item in findings if item.section_path
                            ],
                            include_document_rules=True,
                            document_facts={
                                "remediation": True,
                                "source_rule_run_id": str(request.rule_run_id),
                                "definitions": [
                                    item.model_dump(mode="json") for item in definitions
                                ],
                            },
                        )
                    else:
                        validation = await ChecklistRunner(self.session).run(
                            RunChecklistRequest(
                                document_type_key=document_type_key,
                                document_level=document_level,
                                markdown=current_markdown,
                                run_mode=RunMode.SUGGESTION_VALIDATION,
                                target_heading_paths=[
                                    item.section_path for item in findings if item.section_path
                                ],
                                include_document_rules=True,
                                artifacts=EvaluationArtifacts(
                                    source_chunks=_source_chunks(sources),
                                    document_facts={"remediation": True},
                                ),
                            )
                        )
                    remaining = [
                        _finding_from_read(item)
                        for item in validation.results
                        if item.evaluation_status in _BAD_VALIDATION_STATUSES
                    ]
                else:
                    remaining = []

                blocking_remaining = [item for item in remaining if item.blocking]
                if not blocking_remaining or iteration >= iterations:
                    break
                repair = await self.provider.repair_remediation(
                    request=request,
                    context=context,
                    current_markdown=current_markdown,
                    plan=output.plan,
                    remaining_findings=remaining,
                    prior_patches=[item.model_dump(mode="json") for item in all_patches],
                    sources=sources,
                    definitions=definitions,
                )
                repair_traces.append(repair.metadata)
                if not repair.patches:
                    unresolved.extend(repair.unresolved_questions)
                    break
                if len(all_patches) + len(repair.patches) > request.max_patch_operations:
                    unresolved.append(
                        "Validation repair stopped because the patch limit was reached."
                    )
                    break
                current_markdown = apply_markdown_patches(
                    current_markdown, repair.patches
                ).markdown
                all_patches.extend(repair.patches)
                citations.extend(repair.citations)
                unresolved.extend(repair.unresolved_questions)

            changed_ratio = _changed_ratio(document.markdown, current_markdown)
            warnings: list[str] = []
            if changed_ratio > self.settings.remediation_max_changed_ratio:
                warnings.append(
                    "The remediation exceeds the configured minimal-change threshold "
                    f"({changed_ratio:.1%} > {self.settings.remediation_max_changed_ratio:.1%})."
                )
            human_decision_ids = {
                result_id
                for group in output.plan.groups
                if group.requires_human_decision
                for result_id in group.result_ids
            }
            attempted_ids = {
                result_id
                for group in output.plan.groups
                if not group.requires_human_decision
                for result_id in group.result_ids
            }
            selected_ids = {item.result_id for item in findings}
            skipped_ids = selected_ids - attempted_ids
            blocking_remaining = any(item.blocking for item in remaining)
            if not request.validate_result:
                warnings.append("Business-rule validation was disabled for this remediation.")
            needs_review = bool(
                not request.validate_result
                or unresolved
                or output.plan.global_conflicts
                or human_decision_ids
                or warnings
                or remaining
            )
            status = (
                AssistanceStatus.BLOCKED
                if blocking_remaining
                else AssistanceStatus.NEEDS_REVIEW
                if needs_review
                else AssistanceStatus.COMPLETED
            )
            result = RemediationResult(
                run_id=run.id if run else None,
                draft_id=draft_id,
                revision_id=revision_id,
                status=status,
                source_rule_run_id=request.rule_run_id,
                markdown=current_markdown,
                patches=all_patches,
                changed_character_ratio=changed_ratio,
                remediated_result_ids=sorted(attempted_ids, key=str),
                skipped_result_ids=sorted(skipped_ids, key=str),
                plan=output.plan,
                citations=citations,
                sources=sources,
                definitions=definitions,
                validation_run_id=validation.id if validation else None,
                validation_summary=validation.summary if validation else None,
                remaining_findings=remaining,
                unresolved_questions=unresolved,
                warnings=warnings,
                metadata={
                    **output.metadata,
                    "repair_stages": repair_traces,
                    "source_finding_count": len(findings),
                    "rule_count": len(contract),
                },
            )
            if run is not None:
                run.status = status.value
                run.plan_json = output.plan.model_dump(mode="json")
                run.output_markdown = current_markdown
                run.patches_json = [item.model_dump(mode="json") for item in all_patches]
                run.validation_run_id = validation.id if validation else None
                run.result_json = result.model_dump(mode="json")
                await self.session.commit()
            return result
        except Exception as exc:
            if run is not None:
                run.status = AssistanceStatus.FAILED.value
                run.error_message = str(exc)
                await self.session.commit()
            raise
