from app.domain.markdown import SectionTypeMatcher, parse_markdown
from app.domain.schemas.document import DocumentContent, DocumentSection

MATCHERS = [
    SectionTypeMatcher("purpose", "Purpose", ("Objective",)),
    SectionTypeMatcher("scope", "Scope", ("Applicability",)),
    SectionTypeMatcher("definitions", "Definitions", ("Terms",)),
    SectionTypeMatcher(
        "roles_and_responsibilities",
        "Roles and Responsibilities",
        ("Responsibilities", "Roles & Responsibilities"),
    ),
    SectionTypeMatcher("requirements", "Requirements", ("Policy Requirements",)),
    SectionTypeMatcher("references", "References", ("Authorities",)),
]


def parsed(markdown: str) -> DocumentContent:
    return parse_markdown(markdown, MATCHERS)


def mapped_section(content: DocumentContent, section_type_key: str) -> DocumentSection:
    return next(
        section
        for section in content.sections
        if section.section_type_key == section_type_key
    )
