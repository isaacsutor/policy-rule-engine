import pytest
from pydantic import ValidationError

from app.domain.schemas.rule import ApplicabilityCreate, BusinessRuleDefinition


def base_rule() -> dict:
    return {
        "rule_key": "POLICY.TEST.001",
        "version": "1.0.0",
        "name": "Test rule",
        "description": "A test rule.",
        "category": "testing",
        "status": "active",
        "severity": "medium",
        "blocking": False,
        "capabilities": {
            "review": True,
            "draft": True,
            "suggest": False,
            "autocomplete": False,
            "auto_fix": False,
        },
        "evaluation": {
            "handler": "required_phrase_v1",
            "pass_threshold": 0.9,
            "needs_review_threshold": 0.5,
        },
    }


def test_business_rule_definition_accepts_valid_rule() -> None:
    rule = BusinessRuleDefinition.model_validate(base_rule())
    assert rule.rule_key == "POLICY.TEST.001"
    assert rule.capabilities.draft is True


def test_threshold_order_is_validated() -> None:
    payload = base_rule()
    payload["evaluation"]["needs_review_threshold"] = 0.95
    with pytest.raises(ValidationError):
        BusinessRuleDefinition.model_validate(payload)


def test_section_scope_requires_section_type() -> None:
    with pytest.raises(ValidationError):
        ApplicabilityCreate.model_validate(
            {
                "document_type_key": "policy",
                "target_scope": "section",
                "section_type_key": None,
            }
        )


def test_document_scope_rejects_section_type() -> None:
    with pytest.raises(ValidationError):
        ApplicabilityCreate.model_validate(
            {
                "document_type_key": "policy",
                "target_scope": "document",
                "section_type_key": "purpose",
            }
        )
