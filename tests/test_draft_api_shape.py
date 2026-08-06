from app.main import app


def _request_properties(path: str) -> set[str]:
    schema = app.openapi()
    operation = schema["paths"][path]["post"]
    ref = operation["requestBody"]["content"]["application/json"]["schema"]["$ref"]
    name = ref.rsplit("/", 1)[-1]
    return set(schema["components"]["schemas"][name]["properties"])


def test_operational_endpoints_are_draft_scoped() -> None:
    paths = app.openapi()["paths"]
    assert "/api/v1/authoring/contracts" not in paths
    assert "/api/v1/authoring/validate" not in paths
    assert "/api/v1/checklists/runs" not in paths
    assert "/api/v1/writer/drafts" not in paths
    assert "/api/v1/drafts/{draft_id}/checklist-runs" in paths
    assert "/api/v1/drafts/{draft_id}/writing-runs" in paths


def test_autocomplete_body_does_not_accept_backend_owned_context() -> None:
    properties = _request_properties("/api/v1/drafts/{draft_id}/autocomplete")
    assert not properties.intersection(
        {"markdown", "document_type_key", "document_level", "source_ids", "materials"}
    )


def test_checklist_body_does_not_accept_markdown_or_artifacts() -> None:
    properties = _request_properties("/api/v1/drafts/{draft_id}/checklist-runs")
    assert not properties.intersection(
        {"markdown", "document_type_key", "document_level", "artifacts", "source_chunks"}
    )


def test_writer_body_does_not_accept_sources_or_prior_markdown() -> None:
    properties = _request_properties("/api/v1/drafts/{draft_id}/writing-runs")
    assert not properties.intersection(
        {"title", "document_type_key", "document_level", "prior_markdown", "source_ids", "materials"}
    )


def test_every_public_operation_has_description() -> None:
    schema = app.openapi()
    for path, methods in schema["paths"].items():
        for method, operation in methods.items():
            if method not in {"get", "post", "put", "patch", "delete"}:
                continue
            assert operation.get("summary"), f"Missing summary for {method.upper()} {path}"
            assert operation.get("description"), f"Missing description for {method.upper()} {path}"
