from app.core.enums import RuleCapability
from app.domain.repositories.rule_repository import ApplicableRuleBinding
from app.domain.schemas.authoring import AuthoringContract, ContractConstraint


def compile_authoring_contract(
    *,
    document_type_key: str,
    document_level: str,
    section_type_key: str,
    capability: RuleCapability,
    goal: str | None,
    bindings: list[ApplicableRuleBinding],
) -> AuthoringContract:
    contract = AuthoringContract(
        document_type_key=document_type_key,
        document_level=document_level,
        section_type_key=section_type_key,
        capability=capability,
        goal=goal,
    )
    seen: set[tuple[str, str, str]] = set()
    for binding in bindings:
        rule = binding.definition
        for text in rule.authoring.requirements:
            key = (rule.rule_key, "requirement", text)
            if key not in seen:
                contract.requirements.append(
                    ContractConstraint(
                        rule_key=rule.rule_key,
                        rule_version=rule.version,
                        text=text,
                        severity=rule.severity.value,
                        blocking=rule.blocking,
                    )
                )
                seen.add(key)
        for text in rule.authoring.prohibitions:
            key = (rule.rule_key, "prohibition", text)
            if key not in seen:
                contract.prohibitions.append(
                    ContractConstraint(
                        rule_key=rule.rule_key,
                        rule_version=rule.version,
                        text=text,
                        severity=rule.severity.value,
                        blocking=rule.blocking,
                    )
                )
                seen.add(key)
        for text in rule.authoring.preferred_phrases:
            key = (rule.rule_key, "preferred", text)
            if key not in seen:
                contract.preferred_phrases.append(
                    ContractConstraint(
                        rule_key=rule.rule_key,
                        rule_version=rule.version,
                        text=text,
                        severity=rule.severity.value,
                        blocking=rule.blocking,
                    )
                )
                seen.add(key)
        if rule.authoring.source_requirements:
            contract.source_requirements.append(
                {
                    "rule_key": rule.rule_key,
                    "rule_version": rule.version,
                    **rule.authoring.source_requirements,
                }
            )
        contract.validation_rule_keys.append(rule.rule_key)
    contract.validation_rule_keys = sorted(set(contract.validation_rule_keys))
    return contract
