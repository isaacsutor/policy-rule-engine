# API Endpoint Reference

This reference is generated from the FastAPI OpenAPI schema. Every operational agent and checklist endpoint is scoped to a draft ID; PostgreSQL supplies document classification, stored Markdown, registered sources, persistent materials, authority configuration, and applicable rules.

## `GET /api/v1/catalog/document-types`

**List document types**

Lists classifications available when creating a draft and mapping rule applicability.

---

## `POST /api/v1/catalog/document-types`

**Create a document type**

Administrative endpoint for a reusable document classification and its default authority configuration.

Request model: `DocumentTypeCreate`

| Field | Required | Purpose |
|---|---:|---|
| `key` | Yes |  |
| `display_name` | Yes |  |
| `description` | No |  |
| `default_authority_config_key` | No | Default: `enterprise-policy-v1`. |

---

## `GET /api/v1/catalog/section-types`

**List section types**

Lists section types and heading aliases used to derive structure from raw Markdown.

---

## `POST /api/v1/catalog/section-types`

**Create a section type**

Administrative endpoint for a semantic section type and the Markdown heading aliases that map to it.

Request model: `SectionTypeCreate`

| Field | Required | Purpose |
|---|---:|---|
| `key` | Yes |  |
| `display_name` | Yes |  |
| `description` | No |  |
| `heading_aliases` | No |  |

---

## `POST /api/v1/drafts`

**Create a draft**

Creates the draft aggregate and stores its document type and level once. Subsequent checklist, writer, autocomplete, remediation, and search calls only need the returned draft ID plus action-specific inputs.

Request model: `DocumentCreate`

| Field | Required | Purpose |
|---|---:|---|
| `title` | Yes |  |
| `document_type_key` | Yes |  |
| `document_level` | Yes |  |
| `metadata` | No |  |
| `initial_markdown` | No | Default: ``. |
| `created_by` | No |  |

---

## `POST /api/v1/drafts/parse-preview`

**Preview Markdown parsing**

Developer/editor utility that previews the section tree the backend would derive from unsaved Markdown. Normal checklist and agent operations parse the Markdown already stored on a draft revision and do not use this endpoint.

Request model: `MarkdownParseRequest`

| Field | Required | Purpose |
|---|---:|---|
| `markdown` | Yes |  |
| `metadata` | No |  |

---

## `GET /api/v1/drafts/{draft_id}`

**Get a draft**

Returns the draft's stored classification, metadata, latest Markdown revision, and counts of registered grounding sources and working materials.

---

## `GET /api/v1/drafts/{draft_id}/assistance-runs/{run_id}`

**Get an assistance run**

Returns a persisted autocomplete or remediation run after verifying draft ownership.

---

## `POST /api/v1/drafts/{draft_id}/autocomplete`

**Generate a rule-compliant completion**

Uses the Markdown stored on the draft revision and the supplied cursor or selection. The backend resolves section context, business rules, registered sources, related documents, definitions, authority hierarchy, and persistent working materials.

Request model: `DraftAutocompleteRequest`

| Field | Required | Purpose |
|---|---:|---|
| `cursor_offset` | Yes |  |
| `selection_start` | No |  |
| `selection_end` | No |  |
| `instruction` | No |  |
| `revision_id` | No |  |
| `max_completion_characters` | No | Default: `800`. |
| `validate_result` | No | Default: `True`. |
| `persist_run` | No | Default: `False`. |

---

## `POST /api/v1/drafts/{draft_id}/checklist-runs`

**Run the draft checklist**

Reviews the Markdown stored for the draft's latest or requested revision. The backend loads document type, document level, applicable rules, authority hierarchy, registered sources, related sources, and working materials from PostgreSQL.

Request model: `DraftChecklistRequest`

| Field | Required | Purpose |
|---|---:|---|
| `revision_id` | No |  |
| `run_mode` | No | Uses `RunMode`. |
| `target_heading_paths` | No |  |
| `target_section_types` | No |  |
| `cursor_line` | No |  |
| `include_document_rules` | No | Default: `False`. |

---

## `GET /api/v1/drafts/{draft_id}/checklist-runs/{run_id}`

**Get a draft checklist run**

Returns one checklist run after verifying that it belongs to the draft in the URL.

---

## `POST /api/v1/drafts/{draft_id}/knowledge/definitions/search`

**Search definitions available to a draft**

Searches extracted glossary and definition records from sources registered to the draft, then ranks conflicting candidates using the draft's authority hierarchy.

Request model: `DraftDefinitionSearchRequest`

| Field | Required | Purpose |
|---|---:|---|
| `query` | Yes |  |
| `exact_term` | No | Default: `False`. |
| `max_results` | No | Default: `10`. |
| `include_conflicting` | No | Default: `True`. |

---

## `POST /api/v1/drafts/{draft_id}/knowledge/search`

**Search knowledge registered to a draft**

Searches only the enabled repository sources registered to the draft, with optional related-source expansion. Document type, level, authority hierarchy, and source IDs are resolved from the database rather than accepted from the client.

Request model: `DraftKnowledgeSearchRequest`

| Field | Required | Purpose |
|---|---:|---|
| `query` | Yes |  |
| `source_kinds` | No |  |
| `authority_classes` | No |  |
| `max_results` | No | Default: `10`. |
| `use_semantic` | No | Default: `True`. |
| `include_related_sources` | No | Default: `True`. |

---

## `GET /api/v1/drafts/{draft_id}/materials`

**List draft working materials**

Returns persistent notes and uploaded textual materials available to the draft's agents.

---

## `POST /api/v1/drafts/{draft_id}/materials`

**Add draft working material**

Stores a brain dump, requirement list, notes, prior draft, or other working material once. Writer, autocomplete, and remediation agents load these records automatically.

Request model: `DraftMaterialCreate`

| Field | Required | Purpose |
|---|---:|---|
| `title` | Yes |  |
| `content` | Yes |  |
| `raw_format` | No | Default: `markdown`. |
| `material_kind` | No | Default: `reference`. |
| `authority_class` | No | Default: `user_provided_material`. |
| `metadata` | No |  |

---

## `DELETE /api/v1/drafts/{draft_id}/materials/{material_id}`

**Remove draft working material**

Soft-removes working material from future agent context while preserving its database record.

---

## `POST /api/v1/drafts/{draft_id}/remediations`

**Remediate checklist findings**

Builds minimal Markdown patches for selected findings from a checklist run belonging to the draft. If no checklist run is supplied, the latest completed run is used. Grounding and rule validation are resolved entirely by the backend.

Request model: `DraftRemediationRequest`

| Field | Required | Purpose |
|---|---:|---|
| `checklist_run_id` | No |  |
| `result_ids` | No |  |
| `include_statuses` | No |  |
| `user_goal` | No |  |
| `strategy` | No | Uses `RemediationStrategy`. |
| `validate_result` | No | Default: `True`. |
| `persist_run` | No | Default: `True`. |
| `max_repair_iterations` | No |  |
| `max_patch_operations` | No | Default: `30`. |

---

## `POST /api/v1/drafts/{draft_id}/revisions`

**Save a draft revision**

Stores a new immutable Markdown revision. Frontends should save or autosave a revision before invoking draft-scoped autocomplete or review when current editor content must be included.

Request model: `DocumentRevisionCreate`

| Field | Required | Purpose |
|---|---:|---|
| `markdown` | Yes |  |
| `change_summary` | No |  |
| `created_by` | No |  |

---

## `GET /api/v1/drafts/{draft_id}/sources`

**List registered grounding sources**

Lists the repository sources that backend agents and evaluators may use for this draft.

---

## `POST /api/v1/drafts/{draft_id}/sources`

**Register a grounding source**

Associates an existing knowledge-repository source with the draft. Once registered, the backend automatically considers it for checklist evaluation, drafting, autocomplete, remediation, definition lookup, and draft-scoped search.

Request model: `DraftSourceRegistrationCreate`

| Field | Required | Purpose |
|---|---:|---|
| `source_id` | Yes |  |
| `role` | No | Default: `grounding`. |
| `priority` | No | Default: `0`. |
| `enabled` | No | Default: `True`. |
| `include_related_sources` | No | Default: `True`. |
| `metadata` | No |  |

---

## `DELETE /api/v1/drafts/{draft_id}/sources/{source_id}`

**Unregister a grounding source**

Removes a source from the draft's automatic grounding context without deleting it from the repository.

---

## `POST /api/v1/drafts/{draft_id}/writing-runs`

**Generate or revise a draft**

Runs the grounded writer for a stored draft. For scratch mode it creates a complete Markdown document. For revision mode it loads the selected stored revision and proposes the smallest patches that satisfy the revision purpose. Registered sources and working materials are loaded automatically.

Request model: `DraftWriterRequest`

| Field | Required | Purpose |
|---|---:|---|
| `mode` | Yes | Uses `WritingMode`. |
| `purpose` | Yes |  |
| `revision_reason` | No |  |
| `user_instructions` | No |  |
| `target_section_types` | No |  |
| `audience` | No |  |
| `revision_id` | No |  |
| `validate_result` | No | Default: `True`. |
| `persist_run` | No | Default: `True`. |

---

## `GET /api/v1/drafts/{draft_id}/writing-runs/{run_id}`

**Get a writing run**

Returns the research plan, evidence, writing plan, generated Markdown or patches, and validation results for a draft-owned writing run.

---

## `GET /api/v1/health`

**Check API health**

Reports service availability, the configured semantic provider, and registered rule evaluator handlers.

---

## `POST /api/v1/knowledge/sources`

**Ingest a repository source**

Administrative endpoint that parses, chunks, optionally embeds, and extracts definitions from an authoritative or supporting source. Register the returned source to one or more drafts through POST /drafts/{draft_id}/sources.

Request model: `KnowledgeSourceCreate`

| Field | Required | Purpose |
|---|---:|---|
| `collection_key` | Yes |  |
| `source_key` | Yes |  |
| `version` | No | Default: `1`. |
| `title` | Yes |  |
| `source_kind` | No | Default: `authoritative_document`. |
| `authority_class` | Yes |  |
| `status` | No | Default: `active`. |
| `effective_date` | No |  |
| `expiration_date` | No |  |
| `raw_format` | No | Default: `markdown`. |
| `content` | Yes |  |
| `metadata` | No |  |
| `supersedes_source_id` | No |  |
| `extract_definitions` | No | Default: `True`. |
| `generate_embeddings` | No | Default: `True`. |

---

## `GET /api/v1/knowledge/sources/{source_id}`

**Get a repository source**

Returns source metadata and ingestion counts for repository administration.

---

## `GET /api/v1/knowledge/sources/{source_id}/related`

**List related repository sources**

Shows incoming and outgoing source relationships used by grounded research.

---

## `POST /api/v1/knowledge/sources/{source_id}/relationships`

**Create a source relationship**

Administrative endpoint for supersedes, implements, references, derived-from, related, conflict, and parent relationships used by hierarchy-aware retrieval.

Request model: `SourceRelationshipCreate`

| Field | Required | Purpose |
|---|---:|---|
| `related_source_id` | Yes |  |
| `relationship_type` | Yes |  |
| `metadata` | No |  |

---

## `GET /api/v1/rules`

**List business rules**

Lists rule versions with their separate document and section applicability mappings.

---

## `POST /api/v1/rules`

**Create a business rule**

Creates an immutable rule version and its document-type/section-type applicability mappings.

Request model: `BusinessRuleCreate`

| Field | Required | Purpose |
|---|---:|---|
| `rule` | Yes | Uses `BusinessRuleDefinition`. |
| `applicability` | Yes |  |

---

## `GET /api/v1/rules/applicable`

**Preview applicable rules**

Administrative preview of rule resolution for a document type, optional section type, and capability. Operational draft actions resolve this automatically.

---

## `GET /api/v1/rules/{rule_id}`

**Get a business rule**

Returns one rule version and all of its applicability mappings.

---

## `POST /api/v1/rules/{rule_id}/applicability`

**Add rule applicability**

Adds document-type or section-type applicability records without modifying the rule JSON or any draft.

---
