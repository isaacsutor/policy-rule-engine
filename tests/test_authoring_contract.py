from uuid import uuid4

from app.core.enums import RuleCapability
from app.db.models import BusinessRule, RuleApplicability
from app.domain.repositories.rule_repository import ApplicableRuleBinding
from app.domain.schemas.rule import BusinessRuleDefinition
from app.domain.services.authoring_contract import compile_authoring_contract


def make_binding() -> ApplicableRuleBinding:
    definition = BusinessRuleDefinition.model_validate(
        {
            "rule_key": "POLICY.WORDING.001",
            "version": "1.0.0",
            "name": "Clear obligations",
            "description": "Require clear obligation wording.",
            "category": "wording",
            "status": "active",
            "severity": "high",
            "blocking": False,
            "capabilities": {
                "review": True,
                "draft": True,
                "suggest": True,
                "autocomplete": True,
                "auto_fix": False,
            },
            "evaluation": {
                "handler": "prohibited_phrase_v1",
                "parameters": {"phrases": ["as needed"]},
            },
            "authoring": {
                "requirements": ["Define a measurable trigger for each obligation."],
                "prohibitions": ["Do not use 'as needed' without a trigger."],
                "preferred_phrases": ["at least annually"],
                "source_requirements": {"require_source_location": True},
            },
        }
    )
    rule = BusinessRule(
        id=uuid4(),
        rule_key=definition.rule_key,
        version=definition.version,
        name=definition.name,
        description=definition.description,
        category=definition.category,
        status=definition.status.value,
        severity=definition.severity.value,
        blocking=definition.blocking,
        evaluator_key=definition.evaluation.handler,
        definition_json=definition.model_dump(mode="json"),
        checksum="x" * 64,
    )
    applicability = RuleApplicability(
        id=uuid4(),
        business_rule_id=rule.id,
        document_type_id=uuid4(),
        section_type_id=uuid4(),
        target_scope="section",
        enabled=True,
        conditions_json={},
    )
    return ApplicableRuleBinding(
        rule=rule,
        applicability=applicability,
        document_type_key="policy",
        section_type_key="requirements",
        definition=definition,
    )


def test_compiles_authoring_guidance_from_applicable_rules() -> None:
    contract = compile_authoring_contract(
        document_type_key="policy",
        document_level="enterprise",
        section_type_key="requirements",
        capability=RuleCapability.DRAFT,
        goal="Draft access review requirements",
        bindings=[make_binding()],
    )
    assert contract.requirements[0].rule_key == "POLICY.WORDING.001"
    assert "as needed" in contract.prohibitions[0].text
    assert contract.validation_rule_keys == ["POLICY.WORDING.001"]
    assert contract.source_requirements[0]["require_source_location"] is True
