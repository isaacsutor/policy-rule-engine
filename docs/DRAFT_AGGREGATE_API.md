# Draft Aggregate and API Context Resolution

## Purpose

This design prevents the frontend from becoming responsible for reconstructing backend context. A browser should not need to know which source IDs, source chunks, definitions, authority configuration, document type, document level, rule versions, or section objects an agent needs.

The draft ID is the stable aggregate identifier.

## Database ownership

| Context | Stored in |
|---|---|
| Draft classification | `documents.document_type_id`, `documents.document_level` |
| Canonical content | `document_revisions.raw_markdown` |
| Derived sections | `document_revisions.parsed_content_json` or regenerated parser output |
| Grounding sources | `draft_knowledge_sources` |
| Brain dumps and requirements | `draft_materials` |
| Applicable rules | `rule_applicability`, resolved by draft classification and parsed section types |
| Authority hierarchy | Application configuration resolved from draft type and level |
| Checklist history | `rule_runs` and `rule_results` linked to the draft and revision |
| Writing history | `writing_runs` linked to the draft and source revision |
| Assistance history | `assistance_runs` linked to the draft and source revision |

## Request boundary

Operational requests contain only information that changes for that action.

### Checklist

```json
{
  "run_mode": "full",
  "revision_id": null
}
```

### Writer

```json
{
  "mode": "revision",
  "purpose": "Update the control frequency.",
  "revision_reason": "The authoritative standard changed."
}
```

### Autocomplete

```json
{
  "cursor_offset": 418,
  "instruction": "Complete this obligation."
}
```

### Remediation

```json
{
  "checklist_run_id": null,
  "result_ids": [],
  "strategy": "minimal"
}
```

No operational request accepts `document_type_key`, `document_level`, `markdown`, `source_ids`, `source_chunks`, `materials`, or an authority hierarchy.

## Hydration sequence

```text
Draft ID
  ↓
Load draft + requested/latest revision
  ↓
Parse stored Markdown
  ↓
Resolve document type, level, and authority configuration
  ↓
Load enabled source registrations and persistent materials
  ↓
Resolve applicable rule versions from parsed section types
  ↓
Search only registered sources and permitted related sources
  ↓
Execute deterministic or ADK workflow
  ↓
Persist run with draft and revision foreign keys
```

## Temporary candidate validation

Writer, autocomplete, and remediation output must be validated before it is saved as a new revision. These services call `ChecklistRunner.run_candidate` with:

- The draft ID
- The source revision ID
- Temporary candidate Markdown
- The appropriate validation mode
- Workflow-specific facts

`run_candidate` loads the same registered sources and rule applicability as a normal draft checklist. The candidate Markdown is stored in the run snapshot for audit, but it does not become canonical content until the application explicitly creates a revision.

## Source registration behavior

A source registration is a permission and relevance hint, not a guarantee that every source chunk will be passed to every agent. Retrieval remains query-driven and bounded.

Registration fields:

- `role`: why the source is associated with the draft
- `priority`: ranking boost among registered sources
- `enabled`: whether the source is currently available
- `include_related_sources`: whether relationship traversal is allowed
- `metadata_json`: draft-specific notes or constraints

## Working materials

Draft materials are deliberately separate from authoritative knowledge sources. A brain dump may guide research and writing, but its default authority class is `user_provided_material`. The authority resolver prevents it from silently overriding approved policy or law.

## Concurrency

Operational requests may include a `revision_id`. When omitted, the latest revision is loaded. Editors should autosave before invoking actions and may send the revision ID they rendered to avoid using a newer revision unexpectedly. A future enhancement should add an explicit `expected_revision_number` conflict response.

## Public endpoint removal

The following legacy endpoints are removed:

- `/authoring/contracts`
- `/authoring/validate`
- `/checklists/runs`
- `/writer/drafts`
- `/authoring/autocomplete`
- `/authoring/remediate`

Their functionality is now available through draft-scoped endpoints or internal services.
