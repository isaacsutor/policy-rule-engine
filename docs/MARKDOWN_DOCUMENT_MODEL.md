# Markdown Document Model

## Decision

Raw Markdown is the canonical content for every document revision. The public API does not require callers to provide sections, section IDs, section types, offsets, or a document AST.

The application derives a section tree when a revision is created or evaluated.

```text
raw Markdown
    -> heading parser
    -> heading tree and source ranges
    -> deterministic section-type matching
    -> rule applicability resolution
    -> checklist or authoring workflow
```

## Public input

Create a document:

```json
{
  "title": "Access Policy",
  "document_type_key": "policy",
  "document_level": "enterprise",
  "initial_markdown": "# Access Policy\n\n## Purpose\n\n..."
}
```

Create a revision:

```json
{
  "markdown": "# Access Policy\n\n## Purpose\n\nUpdated text."
}
```

Run a checklist against the latest stored revision:

```http
POST /api/v1/drafts/{draft_id}/checklist-runs
```

```json
{
  "run_mode": "full"
}
```

The draft ID resolves the stored Markdown, document type, document level, registered sources, authority configuration, and applicable rules. A `revision_id` may be supplied only to pin the run to a particular stored revision.

## Derived section data

The parser creates internal records containing:

- Deterministic internal identifier
- Parent internal identifier
- Heading text and original Markdown
- Heading level
- Heading path
- Duplicate-heading occurrence number
- Matched section type and match method
- Start and end lines
- Start and end character offsets
- Direct body Markdown
- Full subtree content Markdown

Internal IDs are not user-authored identifiers. They exist to correlate checklist results, evidence, patches, and ADK packets during a revision.

## Section-type matching

Section types contain:

- Stable key
- Display name
- Optional heading aliases

The parser normalizes heading numbering and formatting before exact matching. For example:

```text
## 2. Applicability
```

can map to `scope` when `Applicability` is configured as an alias.

Matching is deliberately deterministic. The LLM does not decide applicability. An unmapped heading remains available as document context but does not receive section-scoped rules until it is mapped to a configured section type.

## Targeting existing content

The API supports editor-native targeting:

- Heading path
- Section type
- Cursor line

A full checklist requires no target selector. Cursor-based targeting resolves to the deepest mapped section containing the cursor line.

Parser-generated internal IDs are returned in results for correlation but are not expected as inputs.

## Persistence

Each revision stores:

- Canonical raw Markdown
- Derived parse cache
- Legacy `content_json` compatibility field

Checklist runs store an immutable input snapshot so a historical result can be interpreted against the exact Markdown structure and parser output used at evaluation time.

## Patch implications

A future patch model should target Markdown ranges rather than caller-defined section IDs. Every operation should include:

- Revision ID or source hash
- Start and end offsets
- Expected original text
- Replacement text
- Optional heading path and internal ID for human-readable context

Before committing, the application should verify the expected original text, apply the patch to a temporary Markdown string, reparse it, and rerun impacted rules.

## Future extension

If heading vocabularies differ significantly by document type, add document-type-specific section recognition profiles. Keep those mappings separate from individual documents and separate from business-rule applicability.
