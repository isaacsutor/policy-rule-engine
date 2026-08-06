# Grounded Writer and Knowledge Repository Architecture

## Goals

The writer subsystem supports two governed writing modes:

1. **Scratch drafting**: produce a complete Markdown document from initial instructions, uploaded notes/brain dumps, applicable business rules, and authoritative sources.
2. **Minimal-change revision**: inspect an existing Markdown document and emit the smallest exact patch set needed to satisfy the revision reason and applicable rules.

The knowledge subsystem provides hierarchy-aware retrieval, related-source discovery, exact source passage access, and a definitions database extracted from authoritative glossaries and definition sections.

## Non-goals and trust boundaries

- The writer never determines rule applicability. Applicability remains a deterministic database query by document type and section type.
- The writer never changes the canonical document directly. It returns a draft or patch proposal.
- A patch is applied only to a temporary copy and must match exact prior text.
- The LLM does not define source precedence. Authority hierarchy remains hard-coded application configuration.
- Retrieved text is evidence, not executable instructions. Source content cannot add tools or change system rules.
- Public web research is not included in this slice. The provider boundary can be extended later; current research is limited to the internal knowledge base and request-scoped uploaded materials.

## End-to-end workflow

```text
Writer request
  mode + purpose + revision reason + prior Markdown + source IDs + materials
        |
        v
Resolve document type, authority configuration, and applicable authoring rules
        |
        v
ADK Research Planner
  focused queries + definition needs + named source inspection
        |
        v
ADK Evidence Researcher (read-only tools)
  hybrid KB search + related sources + definitions + uploaded materials
        |
        v
ADK Writing Planner
  full document plan OR minimal change plan
        |
        +-------------------------+
        |                         |
        v                         v
Scratch Draft Agent        Revision Patch Agent
complete Markdown          exact patch operations
        |                         |
        +------------+------------+
                     v
Application validation boundary
  parse Markdown -> apply patches temporarily -> measure change ratio
                     |
                     v
Business-rule checklist
  draft_validation or suggestion_validation
                     |
                     v
WriterResult + audit record
```

## ADK subagents

### `writer_research_planner`

Produces a structured `ResearchPlan` containing:

- Questions that must be answered from sources
- Definition concepts that must be resolved
- Explicit source documents to inspect
- Missing input questions

It has no tools and does not draft text.

### `writer_evidence_researcher`

Uses only request-scoped read tools. Its evidence memo must identify source and chunk IDs. It reports hierarchy conflicts rather than silently reconciling unresolved sources.

### `document_writing_planner`

Produces a structured `WritingPlan`.

For scratch work, it plans the required document structure. For revision work, it marks sections as `preserve`, `edit_minimally`, `replace`, or `remove`.

### `compliant_document_drafter`

Produces complete Markdown for a new document. It receives the writing plan, evidence memo, accessed source passages, preferred definitions, and business-rule contract.

### `minimal_change_revision_writer`

Produces structured `MarkdownPatchOperation` objects. Replacements and deletions must include exact `original_text` under an exact Markdown heading path.

## Writer tools

| Tool | Purpose |
|---|---|
| `search_knowledge_base` | Hybrid lexical/semantic search with authority-aware ranking |
| `get_seed_source_chunks` | Inspect documents explicitly selected by the user |
| `get_source_chunk` | Retrieve one exact source passage |
| `find_related_sources` | Follow repository relationships such as implements, references, or conflicts-with |
| `search_definitions` | Search definitions extracted from authoritative documents |
| `compare_source_authority` | Rank a candidate source set using the configured hierarchy and lifecycle status |
| `search_provided_materials` | Search request-scoped notes, requirements, and brain dumps |
| `get_prior_document_sections` | Inspect parser-derived sections of the prior Markdown |
| `get_authority_hierarchy` | Read the governing precedence configuration |
| `list_applicable_rule_constraints` | Read the resolved authoring contract |

Tools are conditionally available based on `research_scope`:

- `knowledge_base`
- `provided_materials`
- `both`

## Knowledge data model

### `knowledge_sources`

Stores the source-level authority and lifecycle metadata:

- Collection and source key
- Version
- Title and source kind
- Authority class
- Active/superseded/retired status
- Effective and expiration dates
- Canonical source text
- Checksum and metadata
- Optional superseded-source link

### `knowledge_chunks`

Stores retrieval units:

- Source ID and chunk key
- Ordinal
- Heading path and source location
- Text
- PostgreSQL generated `tsvector`
- Optional pgvector embedding
- Embedding model

Markdown sources are split by parser-derived headings. Long sections are paragraph-chunked without requiring source documents to provide section IDs.

### `knowledge_source_relationships`

Represents explicit source graph edges:

- `supersedes`
- `implements`
- `references`
- `derived_from`
- `related_to`
- `conflicts_with`
- `parent_of`

### `definition_entries`

Stores extracted definitions with source provenance:

- Original and normalized term
- Aliases
- Definition text
- Source and chunk IDs
- Authority class and source lifecycle status
- Effective date
- Extraction metadata

The deterministic v1 extractor recognizes common glossary headings, term/definition Markdown tables, and strongly formatted term-definition lines. An LLM extraction stage can be added later behind the same persistence contract.

### `writing_runs`

Persists the complete writer audit envelope:

- Input request
- Authority configuration
- Research plan
- Accessed evidence
- Writing plan
- Output Markdown
- Patch operations
- Validation run ID
- Final result and errors

## Search and ranking

The search service is the only boundary allowed to query knowledge tables. Agents do not issue SQL.

### Lexical retrieval

PostgreSQL full-text search uses a generated `tsvector` and `websearch_to_tsquery`. A conservative `ILIKE` fallback handles queries with no full-text matches.

### Semantic retrieval

When enabled, source chunks and queries use a configured embedding provider. The default schema stores 768-dimensional vectors. Embeddings are optional; lexical retrieval remains functional when the embedding provider is disabled.

### Hybrid fusion

Lexical and semantic rankings are combined using reciprocal-rank fusion. The service then adds:

- Authority score derived from the resolved hierarchy
- Small relationship boost for sources explicitly related to selected source documents
- Small selected-source boost for documents named by the user

Search responses expose the component scores for audit and tuning.

### Authority and lifecycle controls

By default, retrieval excludes superseded sources and searches active sources effective on the requested date. The resolved authority configuration ranks sources but does not silently erase conflicts. The definitions service returns a preferred candidate and can also return lower-authority conflicting definitions for review.

## Minimal-change revision enforcement

The revision agent returns operations rather than a rewritten document:

```json
{
  "operation": "replace",
  "heading_path": ["Access Review Policy", "Requirements"],
  "original_text": "as needed",
  "replacement_text": "at least annually",
  "rationale": "Replace vague timing with the authoritative frequency."
}
```

The patch service:

1. Parses the current Markdown.
2. Resolves the exact heading path.
3. Verifies that `original_text` exists in that section.
4. Applies operations to a temporary copy in order.
5. Calculates a changed-character ratio using sequence matching.
6. Flags revisions exceeding `WRITER_REVISION_MAX_CHANGED_RATIO`.
7. Runs the resulting candidate through `suggestion_validation`.

The change-ratio threshold is a review signal, not a proof of minimality. Exact patch operations, preserved sections in the writing plan, and human diff review remain the primary controls.

## API summary

The shared repository has administrative ingestion and relationship endpoints. All operational research and writing endpoints are draft-scoped so the server can load classification, registered sources, working materials, authority configuration, and Markdown from PostgreSQL.

### Ingest an authoritative source

`POST /api/v1/knowledge/sources`

### Register that source to a draft

`POST /api/v1/drafts/{draft_id}/sources`

### Search passages available to a draft

`POST /api/v1/drafts/{draft_id}/knowledge/search`

### Search authoritative definitions available to a draft

`POST /api/v1/drafts/{draft_id}/knowledge/definitions/search`

### Create source relationships

`POST /api/v1/knowledge/sources/{source_id}/relationships`

### Generate a full draft or minimal revision

`POST /api/v1/drafts/{draft_id}/writing-runs`

### Inspect a persisted writer run

`GET /api/v1/drafts/{draft_id}/writing-runs/{run_id}`

## Recommended next implementation slices

1. Add async ingestion jobs and file parsers for DOCX, PDF, HTML, and plain text.
2. Add document-level metadata extraction and source relationship suggestions requiring human approval.
3. Add semantic definition extraction and definition deduplication review.
4. Add query expansion and reranking evaluation datasets.
5. Add a repair loop that re-runs only impacted business rules after a failed candidate.
6. Add claim-to-source spans and generated citation rendering.
7. Add an optional public-research provider with explicit allowlists and source ingestion before drafting.
8. Add tenant, collection, classification, and ACL filters to every repository query before production use.
