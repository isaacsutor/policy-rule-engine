# Autocomplete and Business-Rule Remediation Agents

This document defines the interactive authoring-assistance layer that sits between the
Markdown editor, the business-rule engine, the knowledge repository, and Google ADK.

The governing boundary is:

> Agents propose text and patches. Deterministic application services resolve rules,
> select context, apply changes to temporary Markdown, rerun validation, and decide
> whether a candidate is safe to display or requires review.

## Implemented workflows

### Rule-compliant autocomplete

```text
raw Markdown + cursor/selection
        |
        v
parse Markdown and resolve active section
        |
        v
resolve autocomplete-capable rules
        |
        v
prefetch a small authority-ranked evidence set
        |
        v
rule_compliant_autocomplete ADK agent
        |
        v
apply completion to temporary Markdown
        |
        v
AUTOCOMPLETE checklist validation
        |
        +--> safe_to_offer=true
        or
        +--> blocked / needs review
```

Autocomplete deliberately does not use an open-ended research-agent loop. The application
prefetches a small number of source chunks and explicit definition candidates before the
model call. This reduces latency and makes the evidence set reproducible.

The request uses editor-native offsets:

- `cursor_offset`
- optional `selection_start`
- optional `selection_end`

The client never supplies section IDs. The parser determines the current heading path and
mapped section type.

The agent returns only:

- Completion text
- Confidence
- Source citations
- Unresolved questions
- Assumptions

The application owns the replacement range and constructs the preview Markdown.

### Business-rule remediation

```text
persisted checklist run + selected findings
        |
        v
rule_finding_triage_and_conflict_analyst
        |
        v
remediation_evidence_researcher
        |
        v
business_rules_remediation_writer
        |
        v
apply exact patches to temporary Markdown
        |
        v
SUGGESTION_VALIDATION checklist
        |
        +--> complete
        or
        +--> remediation_validation_repair (bounded loop)
        |
        v
return patch audit, validation, and remaining findings
```

Remediation starts from a persisted checklist run so every proposed change is tied to exact
rule versions, findings, evidence, section locations, and the Markdown snapshot that was
reviewed. The remediation contract is compiled from those immutable result-linked rule
versions rather than re-resolving whichever version is currently active.

The remediation writer returns exact Markdown operations. It never writes directly to the
canonical document revision.

## ADK agents

### `rule_compliant_autocomplete`

Purpose: Generate a short continuation or replacement at the editor cursor.

Inputs:

- Nearby prefix and suffix
- Current heading path and section type
- Resolved autocomplete rule contract
- Small authority-ranked source set
- Explicit definition candidates
- Selected user materials
- User instruction

Restrictions:

- No unrestricted tools
- No rule selection
- No direct document mutation
- No invented facts or definitions
- Completion length is bounded by the request and server configuration

### `rule_finding_triage_and_conflict_analyst`

Purpose: Group overlapping findings and determine a safe remediation sequence.

It identifies:

- Findings addressable by one edit
- Conflicting suggested actions
- Rule-to-rule conflicts
- Source-authority conflicts
- Findings requiring a human policy decision
- Evidence and definition searches needed before writing

It cannot waive rules, change severity, or turn failures into passes.

### `remediation_evidence_researcher`

Purpose: Gather only the evidence required by the remediation plan.

Available read-only tools:

- `search_knowledge_base`
- `get_seed_source_chunks`
- `get_source_chunk`
- `find_related_sources`
- `search_definitions`
- `compare_source_authority`
- `search_provided_materials`
- `get_prior_document_sections`
- `get_authority_hierarchy`
- `list_applicable_rule_constraints`

Tool calls are allowlisted and audited through ADK callbacks.

### `business_rules_remediation_writer`

Purpose: Produce the smallest exact patch set that resolves selected findings.

Required behavior:

- Preserve unrelated text
- Use exact `original_text` for replacement and deletion
- Target parser-derived heading paths
- Cite supporting sources and definitions
- Respect a maximum patch count
- Avoid policy choices marked for human review

### `remediation_validation_repair`

Purpose: Repair remaining or newly introduced validation issues after an initial patch set.

The application controls the iteration count. The agent receives the current temporary
Markdown and prior patches, and may produce only additional minimal operations. The default
maximum is two repair iterations.

## Deterministic services around the agents

### Applicability and rule contracts

Rules are selected by document type, detected section type, and capability:

- `autocomplete` for tab completion
- `suggest` for remediation

Agents receive only the resolved rule contract. They do not inspect the full rule table or
choose which rules are mandatory. Autocomplete runs only rules whose capability explicitly
enables `autocomplete`; rule authors should reserve that capability for checks appropriate
for the editor latency budget.

### Evidence selection

Autocomplete performs application-side retrieval because tool loops are too expensive for
keystroke-oriented interactions. Remediation uses a tool-enabled researcher because the
problem is larger and usually asynchronous from the user's typing cadence.

### Temporary application

All completions and patches are applied to an in-memory Markdown copy. Exact text matching
and heading-path resolution protect against stale or ambiguous edits.

### Validation gate

Autocomplete candidates run through `RunMode.AUTOCOMPLETE`. Remediation candidates run
through `RunMode.SUGGESTION_VALIDATION`. A candidate is never labeled safe merely because
an agent generated it.

### Edit-scope control

Remediation reports a changed-character ratio. A configurable threshold flags broad edits
that violate the minimal-change objective.

## API endpoints

### Autocomplete

```http
POST /api/v1/drafts/{draft_id}/autocomplete
```

See `examples/autocomplete_request.json`.

Important response fields:

- `completion_text`
- `replace_start_offset`
- `replace_end_offset`
- `preview_markdown`
- `safe_to_offer`
- `validation_summary`
- `sources`
- `definitions`

### Remediation

```http
POST /api/v1/drafts/{draft_id}/remediations
```

See `examples/remediation_request.json`.

Important response fields:

- `plan`
- `patches`
- `markdown`
- `changed_character_ratio`
- `remediated_result_ids`
- `skipped_result_ids`
- `remaining_findings`
- `validation_summary`

### Assistance-run audit

```http
GET /api/v1/drafts/{draft_id}/assistance-runs/{run_id}
```

Autocomplete and remediation runs can persist their action-specific input, plan, output, patches, validation
link, source revision, draft ownership, and ADK stage metadata in `assistance_runs`. The frontend does not send Markdown, source IDs, document classification, or authority configuration to these endpoints.

## Additional agents recommended

The following agents would be useful later, but should remain bounded by deterministic
services.

### Change-summary and release-note agent

Generates a reviewer-facing explanation of what changed, why, which rules were resolved,
and which sources support the change. It should consume the final patch audit rather than
re-diffing the document with an LLM.

### Definition curation agent

Reviews definition candidates extracted from the repository, identifies likely duplicates
or conflicts, and proposes aliases. It must not mark a definition authoritative; a human or
a deterministic governance workflow must approve authority and preferred status.

### Source-ingestion metadata agent

Suggests source kind, relationships, effective dates, topics, and candidate supersession
links during ingestion. It should create reviewable metadata proposals only.

### Finding explanation agent

Produces audience-appropriate explanations of a checklist finding for non-specialist users.
It must preserve the original status, evidence, severity, and blocking decision.

### Change-impact planner

For large edits, proposes which sections, extracted facts, rules, and dependent documents
must be re-evaluated. The actual invalidation graph and rerun set should still be calculated
by application code.

## Agents that should not be introduced

Avoid autonomous agents for:

- Determining rule applicability
- Changing authority hierarchy
- Waiving findings
- Publishing document revisions
- Applying patches to canonical content
- Selecting whether a blocking rule may be ignored
- Marking extracted definitions authoritative

Those are governance and transaction decisions, not generative tasks.
