from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.enums import (
    EvaluationStatus,
    ResearchScope,
    RuleCapability,
    RunMode,
    WritingMode,
    WritingStatus,
)
from app.db.models import WritingRun
from app.domain.embeddings import build_embedding_provider
from app.domain.repositories.rule_repository import ApplicableRuleBinding, get_applicable_rule_bindings
from app.domain.schemas.knowledge import DefinitionCandidate, KnowledgeSearchHit
from app.domain.schemas.writer import DraftWriterRequest, WriterRequest, WriterResult
from app.domain.services.checklist_runner import ChecklistRunner
from app.domain.services.draft_context import DraftContextService
from app.domain.services.knowledge_search import KnowledgeSearchService
from app.domain.services.markdown_patch import apply_markdown_patches
from app.domain.services.rule_contract import compile_rule_contract
from app.domain.writer import WriterExecutionContext, WriterProvider


class WriterService:
    """Creates grounded drafts using context registered to a draft aggregate."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        provider: WriterProvider,
    ) -> None:
        self.session = session
        self.settings = settings
        self.provider = provider

    async def generate_for_draft(
        self,
        draft_id: UUID,
        action: DraftWriterRequest,
    ) -> WriterResult:
        context = await DraftContextService(self.session).load(
            draft_id, revision_id=action.revision_id
        )
        prior_markdown = (
            context.document.markdown if action.mode == WritingMode.REVISION else None
        )
        request = WriterRequest(
            mode=action.mode,
            title=context.draft.title,
            document_type_key=context.document_type_key,
            document_level=context.document_level,
            purpose=action.purpose,
            revision_reason=action.revision_reason,
            prior_markdown=prior_markdown,
            source_ids=context.source_ids,
            materials=context.materials,
            user_instructions=action.user_instructions,
            target_section_types=action.target_section_types,
            audience=action.audience,
            research_scope=ResearchScope.BOTH,
            validate_result=action.validate_result,
            persist_run=action.persist_run,
        )
        return await self._generate(request, draft_id=draft_id, revision_id=context.revision.id)

    async def generate(self, request: WriterRequest) -> WriterResult:
        """Legacy/internal entry point retained for provider and unit tests."""

        return await self._generate(request, draft_id=None, revision_id=None)

    async def _generate(
        self,
        request: WriterRequest,
        *,
        draft_id: UUID | None,
        revision_id: UUID | None,
    ) -> WriterResult:
        from app.core.authority import get_authority_config, resolve_authority_config_key
        from app.domain.repositories.rule_repository import get_document_type
        from app.domain.services.document_parser import parse_document_markdown

        document_type = await get_document_type(self.session, request.document_type_key)
        if document_type is None:
            raise ValueError(f"Unknown document type: {request.document_type_key}")
        authority_key = resolve_authority_config_key(
            document_type_key=request.document_type_key,
            document_level=request.document_level,
            default_key=document_type.default_authority_config_key,
        )
        authority = get_authority_config(authority_key)
        capabilities = (
            [RuleCapability.DRAFT]
            if request.mode == WritingMode.SCRATCH
            else [RuleCapability.DRAFT, RuleCapability.SUGGEST]
        )
        bindings: list[ApplicableRuleBinding] = []
        for capability in capabilities:
            bindings.extend(
                await get_applicable_rule_bindings(
                    self.session,
                    document_type_key=request.document_type_key,
                    section_type_keys=None,
                    capability=capability,
                )
            )
        contract = compile_rule_contract(bindings)
        prior_document = (
            await parse_document_markdown(self.session, request.prior_markdown)
            if request.prior_markdown
            else None
        )
        search = KnowledgeSearchService(
            self.session,
            self.settings,
            build_embedding_provider(self.settings),
        )
        run: WritingRun | None = None
        if request.persist_run:
            run = WritingRun(
                document_id=draft_id,
                document_revision_id=revision_id,
                mode=request.mode.value,
                status=WritingStatus.RESEARCHING.value,
                document_type_key=request.document_type_key,
                document_level=request.document_level,
                authority_config_key=authority_key,
                input_json={
                    "draft_id": str(draft_id) if draft_id else None,
                    "revision_id": str(revision_id) if revision_id else None,
                    "mode": request.mode.value,
                    "purpose": request.purpose,
                    "revision_reason": request.revision_reason,
                    "user_instructions": request.user_instructions,
                    "target_section_types": request.target_section_types,
                    "audience": request.audience,
                },
                research_plan_json={},
                research_evidence_json=[],
                writing_plan_json={},
                patches_json=[],
                result_json={},
            )
            self.session.add(run)
            await self.session.flush()

        try:
            output = await self.provider.generate(
                request,
                WriterExecutionContext(
                    authority_config=authority,
                    authority_config_key=authority_key,
                    rule_contract=contract,
                    prior_document=prior_document,
                    knowledge_search=search,
                ),
            )
            warnings: list[str] = []
            changed_ratio: float | None = None
            if request.mode == WritingMode.SCRATCH:
                if not output.markdown:
                    raise ValueError("Scratch writer returned no Markdown")
                markdown = output.markdown
            else:
                assert request.prior_markdown is not None
                if not output.patches:
                    warnings.append("The revision writer proposed no changes.")
                    markdown = request.prior_markdown
                    changed_ratio = 0.0
                else:
                    applied = apply_markdown_patches(request.prior_markdown, output.patches)
                    markdown = applied.markdown
                    changed_ratio = applied.changed_character_ratio
                    if changed_ratio > self.settings.writer_revision_max_changed_ratio:
                        warnings.append(
                            "The proposed revision changes more of the document than the configured "
                            f"minimal-change threshold ({changed_ratio:.1%} > "
                            f"{self.settings.writer_revision_max_changed_ratio:.1%})."
                        )

            source_hits = [
                KnowledgeSearchHit.model_validate(item)
                for item in output.metadata.get("accessed_sources", [])
            ]
            definitions = [
                DefinitionCandidate.model_validate(item)
                for item in output.metadata.get("accessed_definitions", [])
            ]
            validation_run_id: UUID | None = None
            validation_summary = None
            validation_requires_review = False
            if request.validate_result:
                if draft_id is None:
                    warnings.append(
                        "Candidate validation was skipped because this legacy writer request is not "
                        "associated with a stored draft."
                    )
                else:
                    if run is not None:
                        run.status = WritingStatus.VALIDATING.value
                        await self.session.flush()
                    checklist = await ChecklistRunner(self.session).run_candidate(
                        draft_id=draft_id,
                        revision_id=revision_id,
                        markdown=markdown,
                        run_mode=(
                            RunMode.DRAFT_VALIDATION
                            if request.mode == WritingMode.SCRATCH
                            else RunMode.SUGGESTION_VALIDATION
                        ),
                        document_facts={
                            "writer_mode": request.mode.value,
                            "purpose": request.purpose,
                            "revision_reason": request.revision_reason,
                            "definitions": [
                                definition.model_dump(mode="json")
                                for definition in definitions
                            ],
                        },
                    )
                    validation_run_id = checklist.id
                    validation_summary = checklist.summary
                    validation_requires_review = any(
                        result.blocking
                        and result.evaluation_status
                        in {
                            EvaluationStatus.FAIL,
                            EvaluationStatus.NEEDS_REVIEW,
                            EvaluationStatus.NOT_EVALUATED,
                            EvaluationStatus.ERROR,
                        }
                        for result in checklist.results
                    )

            needs_review = bool(
                output.unresolved_questions
                or validation_requires_review
                or (
                    changed_ratio is not None
                    and changed_ratio > self.settings.writer_revision_max_changed_ratio
                )
            )
            status = WritingStatus.NEEDS_REVIEW if needs_review else WritingStatus.COMPLETED
            result = WriterResult(
                run_id=run.id if run else None,
                draft_id=draft_id,
                revision_id=revision_id,
                mode=request.mode,
                status=status,
                markdown=markdown,
                patches=output.patches,
                changed_character_ratio=changed_ratio,
                research_plan=output.research_plan,
                writing_plan=output.writing_plan,
                sources=source_hits,
                definitions=definitions,
                citations=output.citations,
                unresolved_questions=output.unresolved_questions,
                assumptions=output.assumptions,
                validation_run_id=validation_run_id,
                validation_summary=validation_summary,
                warnings=warnings,
                metadata={
                    "provider": self.provider.name,
                    "authority_config_key": authority_key,
                    "rule_contract_count": len(contract),
                    "registered_source_count": len(request.source_ids),
                    "registered_material_count": len(request.materials),
                    **{
                        key: value
                        for key, value in output.metadata.items()
                        if key not in {"accessed_sources", "accessed_definitions"}
                    },
                },
            )
            if run is not None:
                run.status = status.value
                run.research_plan_json = output.research_plan.model_dump(mode="json")
                run.research_evidence_json = [
                    hit.model_dump(mode="json") for hit in source_hits
                ]
                run.writing_plan_json = output.writing_plan.model_dump(mode="json")
                run.output_markdown = markdown
                run.patches_json = [
                    patch.model_dump(mode="json") for patch in output.patches
                ]
                run.validation_run_id = validation_run_id
                run.result_json = result.model_dump(mode="json")
                await self.session.commit()
            return result
        except Exception as exc:
            if run is not None:
                run.status = WritingStatus.FAILED.value
                run.error_message = str(exc)
                await self.session.commit()
            raise
