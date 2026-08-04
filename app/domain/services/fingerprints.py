import hashlib
import json
from typing import Any


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def checksum_json(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def result_fingerprint(
    *, rule_key: str, rule_version: str, target_id: str | None, message: str
) -> str:
    return checksum_json(
        {
            "rule_key": rule_key,
            "rule_version": rule_version,
            "target_id": target_id,
            "message": message,
        }
    )
