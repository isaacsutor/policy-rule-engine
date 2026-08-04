from typing import Any

from pydantic import BaseModel, Field

from app.core.enums import RuleCapability


class AuthoringContractRequest(BaseModel):
    document_type_key: str
    document_level: str
    section_type_key: str
    capability: RuleCapability = RuleCapability.DRAFT
    goal: str | None = None


class ContractConstraint(BaseModel):
    rule_key: str
    rule_version: str
    text: str
    severity: str
    blocking: bool


class AuthoringContract(BaseModel):
    document_type_key: str
    document_level: str
    section_type_key: str
    capability: RuleCapability
    goal: str | None = None
    requirements: list[ContractConstraint] = Field(default_factory=list)
    prohibitions: list[ContractConstraint] = Field(default_factory=list)
    preferred_phrases: list[ContractConstraint] = Field(default_factory=list)
    source_requirements: list[dict[str, Any]] = Field(default_factory=list)
    validation_rule_keys: list[str] = Field(default_factory=list)
