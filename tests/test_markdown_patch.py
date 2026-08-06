import pytest

from app.core.enums import PatchOperationType
from app.domain.schemas.writer import MarkdownPatchOperation
from app.domain.services.markdown_patch import PatchApplicationError, apply_markdown_patches


PRIOR = """# Policy

## Purpose

This policy covers legacy systems.

## Requirements

Owners review access as needed.
"""


def test_applies_small_replacement_inside_heading_path() -> None:
    result = apply_markdown_patches(
        PRIOR,
        [
            MarkdownPatchOperation(
                operation=PatchOperationType.REPLACE,
                heading_path=["Policy", "Requirements"],
                original_text="as needed",
                replacement_text="at least annually",
                rationale="Replace vague timing with the authoritative frequency.",
            )
        ],
    )

    assert "Owners review access at least annually." in result.markdown
    assert result.changed_character_ratio < 0.2


def test_patch_refuses_missing_original_text() -> None:
    with pytest.raises(PatchApplicationError):
        apply_markdown_patches(
            PRIOR,
            [
                MarkdownPatchOperation(
                    operation=PatchOperationType.REPLACE,
                    heading_path=["Policy", "Requirements"],
                    original_text="within 30 days",
                    replacement_text="annually",
                    rationale="Test guarded replacement.",
                )
            ],
        )
