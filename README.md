# Policy Rule Engine

A draft-centric FastAPI, PostgreSQL, Google ADK, and pgvector backend for policy/document writing, rule-based review, grounded research, autocomplete, and remediation.

The central API rule is:

> **The frontend identifies the draft and describes the immediate action. The backend loads the draft's Markdown, classification, rules, authority hierarchy, registered sources, related documents, definitions, working materials, and prior runs from PostgreSQL.**

Operational endpoints do not accept caller-supplied document type keys, document levels, full Markdown, source IDs, source chunks, definition candidates, or uploaded-material arrays.

## Core boundaries

1. **Drafts are aggregate roots.** A draft owns its metadata, immutable Markdown revisions, grounding registrations, working materials, checklist runs, writing runs, and assistance runs.
2. **Rules and applicability are separate.** Rule JSON defines behavior. Relational applicability records determine which document and section types use each rule version.
3. **Raw Markdown is canonical.** Sections, heading paths, offsets, and internal IDs are derived by the backend parser.
4. **Grounding is registered once.** Knowledge sources and brain dumps are associated with a draft and automatically loaded by backend services.
5. **Agents produce candidates.** Python controls rule selection, authority resolution, source filtering, patch application, validation, and persistence.

## Draft aggregate

The database still uses the internal `documents` and `document_revisions` table names, but the public API exposes them as drafts.

```text
Draft
├── document type and level
├── metadata
├── immutable Markdown revisions
├── registered knowledge sources
├── persistent working materials
├── checklist runs and findings
├── writer runs
└── autocomplete/remediation runs
```

### Grounding registrations

`draft_knowledge_sources` associates a repository source with a draft. Registrations include role, priority, enabled status, and whether related sources may be followed.

`draft_materials` stores draft-specific brain dumps, requirement lists, notes, prior drafts, and other textual working material. These records replace repeatedly resending material in every agent request.

## API workflow

### 1. Create a draft

```http
POST /api/v1/drafts
```

```json
{
  "title": "Access Review Policy",
  "document_type_key": "policy",
  "document_level": "enterprise",
  "initial_markdown": "# Access Review Policy\n\n## Purpose\n\n..."
}
```

Document type and level are supplied once, when the draft is created, then stored in PostgreSQL.

### 2. Register repository sources

```http
POST /api/v1/drafts/{draft_id}/sources
```

```json
{
  "source_id": "11111111-1111-1111-1111-111111111111",
  "role": "grounding",
  "priority": 20,
  "include_related_sources": true
}
```

### 3. Store brain dumps or requirements

```http
POST /api/v1/drafts/{draft_id}/materials
```

```json
{
  "title": "Revision notes",
  "material_kind": "brain_dump",
  "content": "Require annual access reviews and preserve unrelated language."
}
```

### 4. Save editor content

```http
POST /api/v1/drafts/{draft_id}/revisions
```

```json
{
  "markdown": "# Access Review Policy\n\n## Requirements\n\n...",
  "change_summary": "Autosave"
}
```

Agent and checklist endpoints use the latest stored revision unless a specific `revision_id` is supplied. This keeps requests small and provides optimistic-concurrency hooks for the editor.

### 5. Run the checklist

```http
POST /api/v1/drafts/{draft_id}/checklist-runs
```

```json
{
  "run_mode": "full"
}
```

The backend parses the entire stored Markdown document, resolves applicable rules, retrieves relevant chunks from registered sources, applies authority hierarchy rules, and persists all checklist findings.

### 6. Generate or revise the draft

```http
POST /api/v1/drafts/{draft_id}/writing-runs
```

Scratch draft:

```json
{
  "mode": "scratch",
  "purpose": "Create the initial enterprise access review policy.",
  "audience": "System owners and administrators"
}
```

Minimal revision:

```json
{
  "mode": "revision",
  "purpose": "Update the review-frequency requirement.",
  "revision_reason": "The governing standard changed to annual review.",
  "user_instructions": ["Preserve unaffected language."]
}
```

The writer receives the title, document classification, current Markdown, registered sources, related sources, definitions, persistent materials, authority hierarchy, and applicable writing rules from the backend.

### 7. Request autocomplete

```http
POST /api/v1/drafts/{draft_id}/autocomplete
```

```json
{
  "cursor_offset": 418,
  "instruction": "Complete the obligation using approved terminology."
}
```

The backend derives the active Markdown section, compiles relevant rule guidance, searches registered sources and definitions, generates a completion, applies it to temporary Markdown, and runs autocomplete validation.

### 8. Remediate findings

```http
POST /api/v1/drafts/{draft_id}/remediations
```

```json
{
  "result_ids": [],
  "strategy": "minimal",
  "user_goal": "Resolve open failures with the smallest supported edits."
}
```

When `checklist_run_id` is omitted, the latest completed checklist run for the draft is used. The backend verifies run ownership, uses the exact rule versions that produced the findings, builds patches, applies them temporarily, and validates the result.

### 9. Search draft knowledge

```http
POST /api/v1/drafts/{draft_id}/knowledge/search
```

```json
{
  "query": "annual access review responsibility",
  "max_results": 10
}
```

Search is automatically restricted to enabled sources registered to the draft, with optional related-source expansion and authority-aware result fusion.

Definitions use:

```http
POST /api/v1/drafts/{draft_id}/knowledge/definitions/search
```

## What happened to “authoring contracts” and “authoring validate”?

They are no longer public endpoints.

An **authoring contract** was the internal compiled representation of applicable writing requirements, prohibitions, preferred terminology, source requirements, and validation rule IDs. The same concept still exists internally as a rule contract used by writer, autocomplete, and remediation workflows, but the frontend has no reason to construct or request it directly.

`authoring validate` duplicated checklist behavior. Candidate validation is now:

- Automatically run inside writer, autocomplete, and remediation workflows; or
- Explicitly run through `POST /drafts/{draft_id}/checklist-runs` for stored Markdown.

## Markdown parsing

Clients provide raw Markdown only. The parser derives:

- Heading hierarchy and paths
- Section type matches from configured aliases
- Line and character ranges
- Direct body and nested content Markdown
- Deterministic internal correlation IDs
- Warnings for unmapped or ambiguous headings

Internal IDs are never accepted from the frontend and may be regenerated from canonical Markdown.

## Business rules

Rules are immutable, versioned JSON stored in `business_rules.definition_json`. Applicability is stored separately in `rule_applicability` by exact rule version, document type, and optional section type.

Included evaluator handlers:

- `required_section_v1`
- `prohibited_phrase_v1`
- `required_phrase_v1`
- `max_words_v1`
- `regex_v1`
- `semantic_rubric_v1`
- `grounded_claim_v1`
- `cross_section_consistency_v1`

Deterministic evaluators run in Python. Semantic handlers dispatch to bounded Google ADK workflows.

## ADK agents

Implemented agent workflows include:

- Semantic rule judge
- Grounded evidence collector and claim judge
- Cross-section consistency judge
- Research planner
- Evidence researcher
- Full-document writer
- Minimal revision patch writer
- Autocomplete agent
- Finding triage and conflict analyst
- Remediation evidence researcher
- Minimal remediation patch writer
- Bounded validation-repair agent

The application selects the required workflow deterministically. Agents cannot alter applicability, authority precedence, source registrations, waivers, or canonical draft content.

## Knowledge repository

PostgreSQL stores:

- Versioned source documents
- Markdown/text chunks
- Full-text search vectors
- Optional pgvector embeddings
- Source lifecycle and supersession
- Bidirectional source relationships
- Extracted definition entries and aliases

Hybrid retrieval combines PostgreSQL full-text ranking, optional vector similarity, authority weighting, explicit registration boosts, and related-source boosts.

## Persistence added in migration 0005

- `draft_knowledge_sources`
- `draft_materials`
- `rule_runs.document_id`
- `writing_runs.document_id`
- `writing_runs.document_revision_id`
- `assistance_runs.document_id`
- `assistance_runs.document_revision_id`

These references make every run draft-relative and auditable.

## Run locally

```bash
docker compose up --build
```

In another terminal:

```bash
make migrate
make seed
```

OpenAPI documentation:

```text
http://localhost:8000/docs
```

Every public endpoint includes an OpenAPI summary, description, and Python docstring explaining its intended use.

## Configuration

```dotenv
DATABASE_URL=postgresql+asyncpg://policy:policy@db:5432/policy_rules

SEMANTIC_PROVIDER=google_adk
WRITER_PROVIDER=google_adk
ASSISTANCE_PROVIDER=google_adk
ADK_MODEL=gemini-flash-latest

KNOWLEDGE_EMBEDDING_PROVIDER=google_genai
KNOWLEDGE_EMBEDDING_MODEL=gemini-embedding-2
KNOWLEDGE_EMBEDDING_DIMENSIONS=768

GOOGLE_GENAI_USE_VERTEXAI=true
GOOGLE_CLOUD_PROJECT=your-project
GOOGLE_CLOUD_LOCATION=us-central1
```

Pin an approved Gemini model version in production rather than using a `latest` alias.

## Tests

```bash
pytest -q
```

The suite verifies parser behavior, evaluator behavior, ADK provider contracts, patch safety, retrieval fusion, draft-scoped request schemas, removal of legacy authoring endpoints, and OpenAPI descriptions.

Additional design documents:

- `docs/DRAFT_AGGREGATE_API.md`
- `docs/MARKDOWN_DOCUMENT_MODEL.md`
- `docs/ADK_ARCHITECTURE.md`
- `docs/WRITER_AND_KNOWLEDGE_ARCHITECTURE.md`
- `docs/ASSISTANCE_AGENTS.md`
