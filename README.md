# Policy Rule Engine

A modular FastAPI and PostgreSQL backend for document review, checklist execution, compliant drafting, writing suggestions, and rule-aware autocomplete.

The project implements one central design rule:

> **Business rules define behavior. Applicability mappings determine where the rules run. Documents do not store rule sets.**

A versioned rule is stored once as JSON. Separate relational applicability rows map that rule version to one or more document types and, for section-scoped rules, one or more section types.

## Current capabilities

- Versioned JSON business rules stored in PostgreSQL `JSONB`
- Separate rule-applicability table for document type and section type mappings
- Structured document revisions containing typed sections
- Full, section, draft-validation, suggestion-validation, autocomplete, incremental, and release-gate run modes
- IDE-style checklist results with pass, fail, needs-review, not-evaluated, and error states
- Separate result disposition states such as open, accepted, fixed, waived, and stale
- Deterministic evaluator plugin registry
- Explicit placeholders for semantic and grounded-review evaluators
- Authoring-contract compilation for drafting and autocomplete
- Hard-coded authority hierarchy resolution by document type and document level
- Rule-run snapshots and result fingerprints for auditability
- Alembic migration, seed data, Docker Compose, and tests

## Architecture

```text
Document revision or inline candidate
                |
                v
       Applicability resolver
  document type + section type + capability
                |
                v
        Applicable rule bindings
                |
                v
          Checklist runner
       /          |           \
Deterministic  Semantic     Cross-section
 evaluators    provider       evaluators
       \          |           /
                v
        Persisted rule results
                |
       +--------+---------+
       |                  |
Checklist UI       Authoring validation
```

### What is deliberately not stored on documents

Documents do **not** contain:

- Rule-set identifiers
- Lists of rule IDs
- Applicability configuration
- Authority hierarchy definitions

A document stores its document type, document level, metadata, and revisions. Rule applicability is resolved at runtime from the current active rule versions and their mappings.

## Data model

### `business_rules`

Stores the immutable, versioned JSON rule definition and searchable metadata:

- `rule_key`
- `version`
- `category`
- `status`
- `severity`
- `blocking`
- `evaluator_key`
- `definition_json`
- `checksum`

Editing an active rule should create a new version rather than mutate historical behavior.

### `rule_applicability`

Maps a rule version to its execution scope:

| Field | Meaning |
|---|---|
| `business_rule_id` | Exact rule version |
| `document_type_id` | Document type to which the rule applies |
| `target_scope` | `document` or `section` |
| `section_type_id` | Required for section scope and null for document scope |
| `enabled` | Allows a mapping to be disabled without deleting it |
| `conditions_json` | Reserved for controlled applicability conditions |

Database constraints enforce:

- A document-scoped mapping cannot reference a section type.
- A section-scoped mapping must reference a section type.
- Duplicate document-level and section-level mappings are rejected.

### Documents and revisions

A document revision uses structured JSON:

```json
{
  "sections": [
    {
      "id": "requirements-1",
      "section_type_key": "requirements",
      "title": "Requirements",
      "body": "Information Owners shall review access at least annually.",
      "metadata": {}
    }
  ],
  "metadata": {}
}
```

Section IDs are stable editor identifiers. Section types drive rule applicability.

### Checklist runs and results

A run records:

- Document revision or inline candidate snapshot
- Document type and level
- Run mode
- Authority configuration key
- Exact rule versions and applicability mappings used
- Result counts and blocking failures

Each result records:

- Rule key, version, name, and category
- Section and target identifiers
- Evaluation status and user disposition
- Severity, blocking flag, and confidence
- Evidence and suggested actions
- Stable fingerprint

This supports an Eclipse-style checklist tree grouped by category, section, and occurrence.

## Rule JSON

Rule behavior is defined in JSON. Applicability is sent alongside it to the API but is stored in a separate table.

```json
{
  "rule": {
    "rule_key": "POLICY.WORDING.VAGUE_OBLIGATIONS",
    "version": "1.0.0",
    "name": "Avoid vague obligation wording",
    "description": "Mandatory sections require measurable triggers or decision standards.",
    "category": "wording",
    "status": "active",
    "severity": "high",
    "blocking": false,
    "capabilities": {
      "review": true,
      "draft": true,
      "suggest": true,
      "autocomplete": true,
      "auto_fix": false
    },
    "evaluation": {
      "handler": "prohibited_phrase_v1",
      "parameters": {
        "phrases": ["as needed", "as appropriate"],
        "case_sensitive": false
      },
      "require_evidence": true
    },
    "authoring": {
      "requirements": [
        "State a frequency, triggering condition, decision owner, or approval standard."
      ],
      "prohibitions": [
        "Do not use vague obligation wording without defining the condition."
      ],
      "preferred_phrases": ["at least annually"],
      "source_requirements": {}
    }
  },
  "applicability": [
    {
      "document_type_key": "policy",
      "target_scope": "section",
      "section_type_key": "requirements",
      "enabled": true,
      "conditions": {}
    }
  ]
}
```

A JSON Schema is provided at [`schemas/business-rule.schema.json`](schemas/business-rule.schema.json). Pydantic performs the authoritative API validation.

## Rule capabilities

Each rule declares where it can be consumed:

| Capability | Usage |
|---|---|
| `review` | Review existing document content |
| `draft` | Constrain or validate generated drafts |
| `suggest` | Constrain and validate proposed document patches |
| `autocomplete` | Supply low-latency cursor-level writing constraints |
| `auto_fix` | Declare whether a safe automatic correction may exist |

The resolver filters applicable rules by capability. This allows a formatting rule to support autocomplete while an approval rule remains review-only.

## Evaluator model

Rule JSON references an evaluator handler. Evaluator code is registered once and can support many rules.

Included evaluators:

- `required_section_v1`
- `prohibited_phrase_v1`
- `required_phrase_v1`
- `max_words_v1`
- `regex_v1`
- `semantic_rubric_v1`
- `grounded_claim_v1`
- `cross_section_consistency_v1`

The final three currently return `not_evaluated` until a semantic provider is configured. The service never treats missing AI analysis as a pass.

### Adding a new evaluator

Create a class under `app/domain/evaluators/`:

```python
from app.domain.evaluators.registry import register_evaluator


@register_evaluator
class MyEvaluator:
    key = "my_evaluator_v1"

    async def evaluate(self, context):
        ...
```

Once registered, any number of JSON rules can reference `my_evaluator_v1` without new routing or orchestration code.

## Authoring contracts

The same rules that produce checklist results are compiled into concise writing constraints.

`POST /api/v1/authoring/contracts` accepts:

```json
{
  "document_type_key": "policy",
  "document_level": "enterprise",
  "section_type_key": "requirements",
  "capability": "draft",
  "goal": "Draft annual access review requirements"
}
```

It returns:

- Required content guidance
- Prohibited wording or behavior
- Preferred phrases
- Source requirements
- Rule keys that must validate the generated candidate

The intended writing flow is:

```text
Resolve applicable rules
        -> compile authoring contract
        -> retrieve authoritative sources
        -> generate candidate text
        -> run draft_validation
        -> repair failures
        -> return draft and unresolved findings
```

Autocomplete uses the same endpoint with the `autocomplete` capability and should validate only the active section or paragraph for low latency.

## Authority hierarchy

Authority precedence is code configuration, not rule or document data. See `app/core/authority.py`.

Resolution uses:

```text
(document_type_key, document_level) -> authority_config_key
```

The resolved hierarchy is recorded on every rule run. Rules may specify source requirements, but they do not redefine enterprise precedence.

## Quick start with Docker

```bash
cp .env.example .env  # optional for local non-Docker commands
docker compose up --build
```

Docker Compose will:

1. Start PostgreSQL.
2. Apply the Alembic migration.
3. Load document types, section types, and example rules.
4. Start FastAPI on port `8000`.

Open:

- API documentation: `http://localhost:8000/docs`
- Health check: `http://localhost:8000/api/v1/health`

## Local development

Python 3.12 or newer is required.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
cp .env.example .env
alembic upgrade head
python -m scripts.seed
uvicorn app.main:app --reload
```

Run tests:

```bash
pytest -q
```

## Example workflow

### 1. Create a document

Use `examples/sample_policy.json`:

```bash
curl -X POST http://localhost:8000/api/v1/documents \
  -H 'Content-Type: application/json' \
  --data @examples/sample_policy.json
```

### 2. Run a checklist against a revision

```json
{
  "document_revision_id": "REVISION_UUID",
  "run_mode": "full",
  "target_section_ids": []
}
```

```bash
curl -X POST http://localhost:8000/api/v1/checklists/runs \
  -H 'Content-Type: application/json' \
  --data @checklist-request.json
```

The sample policy should fail the vague-wording rules and leave the grounding rule as `not_evaluated` until a semantic provider is implemented.

### 3. Validate an inline draft

You can provide either structured section content or raw markdown text. When markdown is supplied, the engine wraps the full document as a single markdown section for evaluation.

```json
{
  "document_type_key": "policy",
  "document_level": "enterprise",
  "run_mode": "draft_validation",
  "content": {
    "markdown": "# Policy\n\nPolicy Owners shall review this policy at least annually."
  },
  "target_section_ids": ["document"]
}
```

```json
{
  "document_type_key": "policy",
  "document_level": "enterprise",
  "run_mode": "draft_validation",
  "content": {
    "sections": [
      {
        "id": "requirements-candidate",
        "section_type_key": "requirements",
        "title": "Requirements",
        "body": "Policy Owners shall review this policy at least annually."
      }
    ]
  },
  "target_section_ids": ["requirements-candidate"]
}
```

## API overview

### Catalog

- `POST /api/v1/catalog/document-types`
- `GET /api/v1/catalog/document-types`
- `POST /api/v1/catalog/section-types`
- `GET /api/v1/catalog/section-types`

### Rules

- `POST /api/v1/rules`
- `GET /api/v1/rules`
- `GET /api/v1/rules/applicable`
- `GET /api/v1/rules/{rule_id}`
- `POST /api/v1/rules/{rule_id}/applicability`

### Documents

- `POST /api/v1/documents`
- `GET /api/v1/documents/{document_id}`
- `POST /api/v1/documents/{document_id}/revisions`

### Checklists

- `POST /api/v1/checklists/runs`
- `GET /api/v1/checklists/runs/{run_id}`

### Authoring

- `POST /api/v1/authoring/contracts`
- `POST /api/v1/authoring/validate`

## Adding a new rule without changing code

A configuration-only rule requires no application deployment when it uses an existing evaluator.

1. Choose an existing evaluator handler.
2. Create and validate the rule JSON.
3. Create applicability mappings for the appropriate document and section types.
4. Add positive, negative, ambiguous, and non-applicable test fixtures.
5. Activate the new immutable rule version.

Example rule files are under `examples/rules/`.

## Adding a new document type or section type

Create catalog entries through the API or seed script. Then map existing rules to the new type through `rule_applicability` rows. Existing documents and rules do not need schema changes.

A new document type may also require a hard-coded authority profile mapping in `app/core/authority.py`.

## Project structure

```text
app/
  api/
    routes/                 FastAPI endpoints
  core/
    authority.py            Hard-coded authority hierarchy profiles
    config.py               Environment configuration
    enums.py                Stable domain states
  db/
    models/                 SQLAlchemy persistence models
    session.py              Async PostgreSQL sessions
  domain/
    evaluators/             Pluggable rule evaluator implementations
    repositories/           Applicability and rule data access
    schemas/                Pydantic API/domain contracts
    services/               Checklist runner and authoring compiler
alembic/
  versions/0001_initial.py  Initial PostgreSQL schema
examples/
  rules/                    Seed rule definitions and mappings
schemas/
  business-rule.schema.json External JSON Schema
scripts/
  seed.py                   Idempotent catalog and rule seeding
tests/                      Domain and evaluator tests
```

## Recommended next implementation slices

1. **Semantic provider interface** for grounded claims, semantic rubrics, and cross-section consistency.
2. **Document artifact pipeline** for claims, obligations, definitions, references, and source-authority maps.
3. **Patch model** for suggestions, temporary application, impacted-rule reruns, and regression detection.
4. **Incremental invalidation graph** based on changed section types and rule dependencies.
5. **Result disposition API** for accept, reject, waive, defer, and mark-fixed actions.
6. **Checklist tree endpoint or frontend** grouped by category, section, and occurrence.
7. **Rule lifecycle and approval endpoints** for draft, testing, approved, active, deprecated, and retired states.
8. **Authentication and authorization** around rule changes, waivers, document approvals, and release gates.

## Known MVP boundaries

- Checklist runs execute synchronously. A task queue should be added for large documents.
- Semantic evaluators are intentionally provider-neutral and not yet connected to an LLM.
- Incremental mode currently resolves the same review rules as a full run; dependency-aware invalidation is the next step.
- Applicability `conditions_json` is reserved but not executed. Use a restricted expression language rather than arbitrary code when this is implemented.
- Documents are represented as structured JSON rather than DOCX-native objects. A parser and patch layer should translate between editor/document formats and this canonical model.
