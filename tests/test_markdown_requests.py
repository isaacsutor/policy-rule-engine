from app.domain.schemas.assistance import DraftAutocompleteRequest
from app.domain.schemas.checklist import DraftChecklistRequest
from app.domain.schemas.document import DocumentCreate, DocumentRevisionCreate
from app.domain.schemas.writer import DraftWriterRequest


def test_document_create_accepts_raw_markdown_without_sections() -> None:
    payload = DocumentCreate.model_validate(
        {
            "title": "Policy",
            "document_type_key": "policy",
            "document_level": "enterprise",
            "initial_markdown": "# Policy\n\n## Purpose\n\nText",
        }
    )
    assert payload.initial_markdown.startswith("# Policy")


def test_revision_accepts_raw_markdown_without_section_ids() -> None:
    payload = DocumentRevisionCreate(markdown="## Scope\n\nAll employees.")
    assert payload.markdown.startswith("## Scope")


def test_draft_checklist_request_contains_only_action_selectors() -> None:
    payload = DraftChecklistRequest.model_validate({"cursor_line": 3})
    assert payload.cursor_line == 3
    assert payload.target_heading_paths == []
    assert not hasattr(payload, "document_type_key")
    assert not hasattr(payload, "markdown")


def test_autocomplete_request_contains_editor_state_not_grounding_payloads() -> None:
    payload = DraftAutocompleteRequest(cursor_offset=12, instruction="Continue the sentence")
    assert payload.cursor_offset == 12
    assert not hasattr(payload, "source_ids")
    assert not hasattr(payload, "materials")
    assert not hasattr(payload, "document_level")


def test_writer_request_uses_draft_context() -> None:
    payload = DraftWriterRequest(
        mode="revision",
        purpose="Update the review frequency.",
        revision_reason="The governing standard changed.",
    )
    assert payload.mode.value == "revision"
    assert not hasattr(payload, "prior_markdown")
    assert not hasattr(payload, "source_ids")
