from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AuthorityConfig:
    key: str
    precedence: tuple[str, ...]
    conflict_behavior: str
    missing_authority_behavior: str


AUTHORITY_CONFIGS: dict[str, AuthorityConfig] = {
    "enterprise-policy-v1": AuthorityConfig(
        key="enterprise-policy-v1",
        precedence=(
            "law_and_regulation",
            "contractual_requirement",
            "enterprise_policy",
            "enterprise_standard",
            "approved_procedure",
            "approved_guidance",
            "approved_reference",
            "prior_document",
            "external_reference",
        ),
        conflict_behavior="needs_review",
        missing_authority_behavior="needs_review",
    ),
    "business-unit-policy-v1": AuthorityConfig(
        key="business-unit-policy-v1",
        precedence=(
            "law_and_regulation",
            "contractual_requirement",
            "enterprise_policy",
            "enterprise_standard",
            "business_unit_policy",
            "approved_procedure",
            "approved_guidance",
            "approved_reference",
            "prior_document",
            "external_reference",
        ),
        conflict_behavior="needs_review",
        missing_authority_behavior="needs_review",
    ),
}


def get_authority_config(key: str) -> AuthorityConfig:
    try:
        return AUTHORITY_CONFIGS[key]
    except KeyError as exc:
        raise ValueError(f"Unknown authority configuration: {key}") from exc

AUTHORITY_PROFILE_MAP: dict[tuple[str, str], str] = {
    ("policy", "enterprise"): "enterprise-policy-v1",
    ("policy", "business_unit"): "business-unit-policy-v1",
    ("procedure", "enterprise"): "enterprise-policy-v1",
    ("procedure", "business_unit"): "business-unit-policy-v1",
    ("technical_standard", "enterprise"): "enterprise-policy-v1",
    ("technical_standard", "business_unit"): "business-unit-policy-v1",
}


def resolve_authority_config_key(
    *, document_type_key: str, document_level: str, default_key: str
) -> str:
    return AUTHORITY_PROFILE_MAP.get((document_type_key, document_level), default_key)
