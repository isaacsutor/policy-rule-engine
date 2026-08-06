from app.domain.markdown import SectionTypeMatcher, parse_markdown


MATCHERS = [
    SectionTypeMatcher("purpose", "Purpose", ("Objective",)),
    SectionTypeMatcher("scope", "Scope", ("Applicability",)),
    SectionTypeMatcher("requirements", "Requirements", ("Policy Requirements",)),
]


def test_extracts_sections_and_generates_internal_ids() -> None:
    markdown = """# Access Policy

## 1. Purpose

Explain the policy.

## Applicability

Applies to all users.

## Requirements

### Access Reviews

Reviews occur annually.
"""
    content = parse_markdown(markdown, MATCHERS)

    purpose = next(section for section in content.sections if section.heading == "1. Purpose")
    scope = next(section for section in content.sections if section.heading == "Applicability")
    requirements = next(
        section for section in content.sections if section.heading == "Requirements"
    )
    child = next(section for section in content.sections if section.heading == "Access Reviews")

    assert purpose.section_type_key == "purpose"
    assert scope.section_type_key == "scope"
    assert scope.section_type_match == "alias"
    assert requirements.section_type_key == "requirements"
    assert child.section_type_key is None
    assert child.parent_internal_id == requirements.internal_id
    assert requirements.content_markdown.endswith("Reviews occur annually.")
    assert requirements.internal_id.startswith("sec_")
    assert content.markdown == markdown


def test_internal_id_is_stable_when_body_changes() -> None:
    first = parse_markdown("## Purpose\n\nFirst body.", MATCHERS)
    second = parse_markdown("## Purpose\n\nChanged body.", MATCHERS)
    assert first.sections[0].internal_id == second.sections[0].internal_id


def test_ignores_headings_inside_fenced_code() -> None:
    markdown = """## Purpose

```markdown
## Requirements
Not a real section.
```

## Scope

Real section.
"""
    content = parse_markdown(markdown, MATCHERS)
    assert [section.heading for section in content.sections] == ["Purpose", "Scope"]


def test_supports_setext_headings() -> None:
    content = parse_markdown("Purpose\n=======\n\nText", MATCHERS)
    assert content.sections[0].section_type_key == "purpose"
    assert content.sections[0].heading_level == 1


def test_reports_unmapped_headings_without_requiring_input_ids() -> None:
    content = parse_markdown("## Custom Section\n\nText", MATCHERS)
    assert content.sections[0].section_type_key is None
    assert any(warning.code == "unmapped_headings" for warning in content.parse_warnings)
