from __future__ import annotations

from typing import Any, Iterable

from app.domain.repositories.rule_repository import ApplicableRuleBinding
from app.domain.schemas.rule import BusinessRuleDefinition


def _contract_item(
    rule: BusinessRuleDefinition,
    *,
    target_scope: str,
    section_type_key: str | None,
) -> dict[str, Any]:
    return {
        "rule_key": rule.rule_key,
        "version": rule.version,
        "name": rule.name,
        "description": rule.description,
        "category": rule.category,
        "severity": rule.severity.value,
        "blocking": rule.blocking,
        "target_scope": target_scope,
        "section_type_key": section_type_key,
        "requirements": rule.authoring.requirements,
        "prohibitions": rule.authoring.prohibitions,
        "preferred_phrases": rule.authoring.preferred_phrases,
        "source_requirements": rule.authoring.source_requirements,
        "suggestion_strategy": rule.authoring.suggestion_strategy,
        "autocomplete_strategy": rule.authoring.autocomplete_strategy,
        "validation_handler": rule.evaluation.handler,
    }


def compile_rule_contract(
    bindings: list[ApplicableRuleBinding],
) -> list[dict[str, Any]]:
    """Compile resolved applicability bindings into a compact agent-facing contract."""

    contract: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str | None]] = set()
    for binding in bindings:
        rule = binding.definition
        key = (rule.rule_key, rule.version, binding.section_type_key)
        if key in seen:
            continue
        seen.add(key)
        contract.append(
            _contract_item(
                rule,
                target_scope=binding.applicability.target_scope,
                section_type_key=binding.section_type_key,
            )
        )
    return contract


def compile_checklist_result_contract(
    results: Iterable[Any],
    *,
    require_suggest_capability: bool = True,
) -> list[dict[str, Any]]:
    """Compile the exact immutable rule versions attached to checklist results.

    Remediation must use the rule definitions that produced the source findings, not a
    newly resolved active version that may have changed since the checklist run.
    """

    contract: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str | None]] = set()
    for result in results:
        business_rule = getattr(result, "business_rule", None)
        if business_rule is None:
            raise ValueError("Checklist result is missing its business-rule relationship")
        rule = BusinessRuleDefinition.model_validate(business_rule.definition_json)
        if require_suggest_capability and not rule.capabilities.suggest:
            continue
        section_type_key = getattr(result, "section_type_key", None)
        key = (rule.rule_key, rule.version, section_type_key)
        if key in seen:
            continue
        seen.add(key)
        contract.append(
            _contract_item(
                rule,
                target_scope=str(getattr(result, "target_scope")),
                section_type_key=section_type_key,
            )
        )
    return contract
