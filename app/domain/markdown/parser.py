from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from app.domain.schemas.document import DocumentContent, DocumentSection, ParseWarning

_ATX_HEADING = re.compile(
    r"^(?P<indent> {0,3})(?P<marks>#{1,6})[\t ]+(?P<title>.*?)(?:[\t ]+#+[\t ]*)?(?:\r?\n)?$"
)
_SETEXT_UNDERLINE = re.compile(r"^ {0,3}(?P<marks>=+|-+)[\t ]*(?:\r?\n)?$")
_FENCE_OPEN = re.compile(r"^ {0,3}(?P<marks>`{3,}|~{3,})")
_HTML_TAG = re.compile(r"<[^>]+>")
_LINK = re.compile(r"!?(?:\[([^\]]+)\])(?:\([^)]*\)|\[[^\]]*\])")
_NUMBERING_PREFIX = re.compile(
    r"^(?:(?:section|part|article|chapter)\s+)?"
    r"(?:[A-Z]|[IVXLCDM]+|\d+(?:\.\d+)*)"
    r"(?:\s*[-:.)]\s*|\s+)",
    flags=re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class SectionTypeMatcher:
    key: str
    display_name: str
    aliases: tuple[str, ...] = ()


@dataclass(slots=True)
class _Heading:
    title: str
    level: int
    start_line: int
    content_start_line: int
    heading_markdown: str
    parent_index: int | None = None
    path: tuple[str, ...] = ()
    occurrence: int = 1
    section_type_key: str | None = None
    match_method: str = "unmapped"


def normalize_heading(value: str) -> str:
    """Normalize visible heading text for deterministic section-type matching."""

    value = _LINK.sub(lambda match: match.group(1) or "", value)
    value = _HTML_TAG.sub(" ", value)
    value = value.replace("&", " and ")
    value = re.sub(r"[`*_~]", "", value)
    value = _NUMBERING_PREFIX.sub("", value.strip())
    value = value.casefold().replace("_", " ").replace("-", " ")
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


def _matcher_index(
    matchers: list[SectionTypeMatcher],
) -> tuple[dict[str, tuple[str, str]], dict[str, list[str]]]:
    index: dict[str, tuple[str, str]] = {}
    collisions: dict[str, list[str]] = defaultdict(list)
    for matcher in matchers:
        candidates = [
            (matcher.display_name, "display_name"),
            (matcher.key.replace("_", " ").replace("-", " "), "key"),
            *((alias, "alias") for alias in matcher.aliases),
        ]
        for candidate, method in candidates:
            normalized = normalize_heading(candidate)
            if not normalized:
                continue
            collisions[normalized].append(matcher.key)
            index.setdefault(normalized, (matcher.key, method))
    return index, collisions


def _line_offsets(lines: list[str]) -> list[int]:
    offsets = [0]
    running = 0
    for line in lines:
        running += len(line)
        offsets.append(running)
    return offsets


def _extract_headings(lines: list[str]) -> list[_Heading]:
    headings: list[_Heading] = []
    fence_char: str | None = None
    fence_length = 0
    line_index = 0

    while line_index < len(lines):
        line = lines[line_index]
        fence = _FENCE_OPEN.match(line)
        if fence:
            marks = fence.group("marks")
            if fence_char is None:
                fence_char = marks[0]
                fence_length = len(marks)
            elif marks[0] == fence_char and len(marks) >= fence_length:
                fence_char = None
                fence_length = 0
            line_index += 1
            continue

        if fence_char is not None:
            line_index += 1
            continue

        atx = _ATX_HEADING.match(line)
        if atx:
            title = atx.group("title").strip()
            if title:
                headings.append(
                    _Heading(
                        title=title,
                        level=len(atx.group("marks")),
                        start_line=line_index,
                        content_start_line=line_index + 1,
                        heading_markdown=line.rstrip("\r\n"),
                    )
                )
            line_index += 1
            continue

        if line_index + 1 < len(lines) and line.strip():
            underline = _SETEXT_UNDERLINE.match(lines[line_index + 1])
            if underline:
                title = line.strip()
                headings.append(
                    _Heading(
                        title=title,
                        level=1 if underline.group("marks")[0] == "=" else 2,
                        start_line=line_index,
                        content_start_line=line_index + 2,
                        heading_markdown=(line + lines[line_index + 1]).rstrip("\r\n"),
                    )
                )
                line_index += 2
                continue

        line_index += 1

    return headings


def _assign_hierarchy(headings: list[_Heading]) -> None:
    stack: list[int] = []
    path_counts: Counter[tuple[str, ...]] = Counter()

    for index, heading in enumerate(headings):
        while stack and headings[stack[-1]].level >= heading.level:
            stack.pop()
        heading.parent_index = stack[-1] if stack else None
        parent_path = (
            headings[heading.parent_index].path
            if heading.parent_index is not None
            else ()
        )
        heading.path = (*parent_path, heading.title)
        normalized_path = tuple(normalize_heading(part) for part in heading.path)
        path_counts[normalized_path] += 1
        heading.occurrence = path_counts[normalized_path]
        stack.append(index)


def _stable_internal_id(heading: _Heading) -> str:
    normalized_path = "/".join(normalize_heading(part) for part in heading.path)
    identity = f"{normalized_path}#{heading.occurrence}"
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
    return f"sec_{digest}"


def parse_markdown(
    markdown: str,
    section_types: list[SectionTypeMatcher],
    *,
    metadata: dict | None = None,
) -> DocumentContent:
    """Parse raw Markdown into a derived section tree.

    The caller supplies only Markdown. Section IDs, heading paths, source offsets, and
    section-type matches are generated internally. The raw Markdown remains canonical.
    """

    lines = markdown.splitlines(keepends=True)
    offsets = _line_offsets(lines)
    headings = _extract_headings(lines)
    _assign_hierarchy(headings)
    matcher_index, collisions = _matcher_index(section_types)
    warnings: list[ParseWarning] = []

    for normalized, keys in collisions.items():
        unique_keys = sorted(set(keys))
        if len(unique_keys) > 1:
            warnings.append(
                ParseWarning(
                    code="ambiguous_section_alias",
                    message=(
                        f"Heading matcher '{normalized}' maps to multiple section types: "
                        f"{', '.join(unique_keys)}. The first catalog match will be used."
                    ),
                    data={"normalized_heading": normalized, "section_type_keys": unique_keys},
                )
            )

    for heading in headings:
        match = matcher_index.get(normalize_heading(heading.title))
        if match:
            heading.section_type_key, heading.match_method = match

    internal_ids = [_stable_internal_id(heading) for heading in headings]
    sections: list[DocumentSection] = []

    for index, heading in enumerate(headings):
        own_end_line = headings[index + 1].start_line if index + 1 < len(headings) else len(lines)
        subtree_end_line = len(lines)
        for later in headings[index + 1 :]:
            if later.level <= heading.level:
                subtree_end_line = later.start_line
                break

        parent_internal_id = (
            internal_ids[heading.parent_index] if heading.parent_index is not None else None
        )
        start_offset = offsets[heading.start_line]
        end_offset = offsets[subtree_end_line]
        content_start_offset = offsets[heading.content_start_line]
        own_end_offset = offsets[own_end_line]

        sections.append(
            DocumentSection(
                internal_id=internal_ids[index],
                parent_internal_id=parent_internal_id,
                heading=heading.title,
                heading_markdown=heading.heading_markdown,
                heading_level=heading.level,
                heading_path=list(heading.path),
                occurrence=heading.occurrence,
                section_type_key=heading.section_type_key,
                section_type_match=heading.match_method,
                start_line=heading.start_line + 1,
                end_line=subtree_end_line,
                content_start_line=heading.content_start_line + 1,
                start_offset=start_offset,
                end_offset=end_offset,
                body_markdown=markdown[content_start_offset:own_end_offset].strip(),
                content_markdown=markdown[content_start_offset:end_offset].strip(),
            )
        )

    preamble_end = headings[0].start_line if headings else len(lines)
    if not headings and markdown.strip():
        warnings.append(
            ParseWarning(
                code="no_headings_found",
                message="No Markdown headings were found; only document-scoped rules can run.",
            )
        )

    unmatched = [section.heading for section in sections if section.section_type_key is None]
    if unmatched:
        warnings.append(
            ParseWarning(
                code="unmapped_headings",
                message="Some headings do not map to a configured section type.",
                data={"headings": unmatched},
            )
        )

    return DocumentContent(
        format="markdown",
        markdown=markdown,
        preamble_markdown="".join(lines[:preamble_end]).strip(),
        sections=sections,
        parse_warnings=warnings,
        metadata=metadata or {},
    )
