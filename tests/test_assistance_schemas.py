from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.domain.schemas.assistance import AutocompleteRequest, RemediationRequest


def test_autocomplete_accepts_cursor_and_selection() -> None:
    request = AutocompleteRequest(
        document_type_key="policy",
        document_level="enterprise",
        markdown="# Policy\n\nText",
        cursor_offset=12,
        selection_start=10,
        selection_end=14,
    )
    assert request.selection_start == 10


def test_autocomplete_rejects_offset_outside_markdown() -> None:
    with pytest.raises(ValidationError):
        AutocompleteRequest(
            document_type_key="policy",
            document_level="enterprise",
            markdown="text",
            cursor_offset=8,
        )


def test_remediation_defaults_to_failed_and_review_findings() -> None:
    request = RemediationRequest(rule_run_id=uuid4())
    assert {item.value for item in request.include_statuses} == {"fail", "needs_review"}
