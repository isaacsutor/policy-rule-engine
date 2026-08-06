from app.domain.services.knowledge_ingestion import (
    extract_definitions,
    prepare_chunks,
)


def test_markdown_ingestion_chunks_by_heading() -> None:
    chunks = prepare_chunks(
        "# Policy\n\nIntro.\n\n## Purpose\n\nExplain purpose.\n\n## Requirements\n\nDo the thing.",
        "markdown",
    )

    assert [chunk.heading_path for chunk in chunks] == [
        ["Policy"],
        ["Policy", "Purpose"],
        ["Policy", "Requirements"],
    ]
    assert "Do the thing" in chunks[-1].text


def test_extracts_definitions_from_glossary_lines_and_tables() -> None:
    chunks = prepare_chunks(
        """# Standard

## Definitions

- **System Owner**: The individual accountable for the information system.

| Term | Definition |
|---|---|
| Review Period | The interval between required formal reviews. |
""",
        "markdown",
    )

    definitions = [item for chunk in chunks for item in extract_definitions(chunk)]

    assert ("System Owner", "The individual accountable for the information system.") in definitions
    assert ("Review Period", "The interval between required formal reviews.") in definitions
