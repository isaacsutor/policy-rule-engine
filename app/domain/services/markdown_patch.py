from __future__ import annotations

import hashlib
from dataclasses import dataclass
from difflib import SequenceMatcher

from app.core.enums import PatchOperationType
from app.domain.markdown import parse_markdown
from app.domain.schemas.writer import MarkdownPatchOperation


class PatchApplicationError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class AppliedPatchResult:
    markdown: str
    changed_character_ratio: float
    applied_count: int


def _section_for_path(markdown: str, heading_path: list[str]):
    parsed = parse_markdown(markdown, [])
    expected = tuple(heading_path)
    matches = [section for section in parsed.sections if tuple(section.heading_path) == expected]
    if not matches:
        raise PatchApplicationError(f"Heading path not found: {' > '.join(heading_path)}")
    if len(matches) > 1:
        raise PatchApplicationError(
            f"Heading path is ambiguous: {' > '.join(heading_path)}"
        )
    return matches[0]


def _find_occurrence(haystack: str, needle: str, occurrence: int) -> int:
    start = 0
    found = -1
    for _ in range(occurrence):
        found = haystack.find(needle, start)
        if found < 0:
            return -1
        start = found + len(needle)
    return found


def apply_markdown_patches(
    markdown: str,
    operations: list[MarkdownPatchOperation],
) -> AppliedPatchResult:
    working = markdown
    # Resolve and apply each operation against the current temporary document. This is
    # intentionally sequential so later operations may target text created by earlier ones.
    for operation in operations:
        if operation.operation == PatchOperationType.APPEND:
            separator = "" if not working or working.endswith("\n") else "\n"
            working = f"{working}{separator}{operation.replacement_text}"
            continue

        section = _section_for_path(working, operation.heading_path)
        if operation.operation == PatchOperationType.INSERT_BEFORE:
            insert_at = section.start_offset
            working = (
                working[:insert_at]
                + operation.replacement_text.rstrip()
                + "\n\n"
                + working[insert_at:]
            )
            continue
        if operation.operation == PatchOperationType.INSERT_AFTER:
            insert_at = section.end_offset
            prefix = "" if working[:insert_at].endswith("\n\n") else "\n\n"
            working = (
                working[:insert_at]
                + prefix
                + operation.replacement_text.rstrip()
                + "\n"
                + working[insert_at:]
            )
            continue

        assert operation.original_text is not None
        section_text = working[section.start_offset : section.end_offset]
        relative = _find_occurrence(
            section_text,
            operation.original_text,
            operation.occurrence,
        )
        if relative < 0:
            original_hash = hashlib.sha256(
                operation.original_text.encode("utf-8")
            ).hexdigest()[:12]
            raise PatchApplicationError(
                "Patch original_text was not found in section "
                f"{' > '.join(operation.heading_path)} (hash={original_hash})."
            )
        start = section.start_offset + relative
        end = start + len(operation.original_text)
        replacement = (
            "" if operation.operation == PatchOperationType.DELETE else operation.replacement_text
        )
        working = working[:start] + replacement + working[end:]

    ratio = 1.0 - SequenceMatcher(a=markdown, b=working, autojunk=False).ratio()
    return AppliedPatchResult(
        markdown=working,
        changed_character_ratio=round(max(0.0, min(1.0, ratio)), 6),
        applied_count=len(operations),
    )
