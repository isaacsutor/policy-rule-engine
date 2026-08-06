import json
from pathlib import Path
from types import SimpleNamespace

from app.domain.services.rule_contract import compile_checklist_result_contract


def test_remediation_contract_uses_exact_result_rule_version() -> None:
    payload = json.loads(
        Path("examples/rules/policy_prohibited_vague_wording.json").read_text()
    )["rule"]
    result = SimpleNamespace(
        business_rule=SimpleNamespace(definition_json=payload),
        target_scope="section",
        section_type_key="requirements",
    )
    contract = compile_checklist_result_contract([result])
    assert contract[0]["rule_key"] == payload["rule_key"]
    assert contract[0]["version"] == payload["version"]
    assert contract[0]["section_type_key"] == "requirements"
