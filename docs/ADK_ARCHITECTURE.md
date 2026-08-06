# Google ADK Semantic Evaluation Architecture

## Purpose

Deterministic evaluators remain the default for rules that can be checked with code. Google ADK is invoked only when a rule requires semantic interpretation, authoritative-source analysis, or cross-section reasoning.

The integration preserves one domain contract:

```text
BusinessRuleDefinition + RuleEvaluationContext
                     |
                     v
             Rule evaluator handler
                     |
        +------------+-------------+
        |                          |
 deterministic evaluator      semantic provider
                                   |
                              Google ADK workflow
                                   |
                                   v
                         EvaluationOutcome
```

The checklist runner does not know which model or agent implementation produced the result. It persists the same `EvaluationOutcome` shape for deterministic and ADK-backed checks.

## Design constraints

1. Applicability is resolved before ADK is called.
2. Python selects the workflow from the evaluator handler; an LLM does not route or skip required rules.
3. The model evaluates one rule and one target at a time.
4. Agents receive a bounded evaluation packet, not unrestricted database access.
5. Tools are invocation-scoped, read-only, allowlisted, and audited.
6. A structured judge produces the final status.
7. Missing or malformed AI output never becomes a pass.
8. Rule thresholds and evidence requirements are enforced after the model returns.
9. Source hierarchy remains hard-coded in application configuration and is supplied as data to the agent.
10. Generated remediations are candidates until they are applied to a temporary document and revalidated.

## Current workflows

### 1. Semantic rubric judge

Used by `semantic_rubric_v1`.

```text
Evaluation packet
      |
      v
semantic_rule_judge
      |
      v
AgentEvaluationResult
```

This workflow has no tools. The complete target and relevant context are already in the evaluation packet. The agent uses a Pydantic `output_schema` to return a strict checklist result.

### 2. Grounded claim workflow

Used by `grounded_claim_v1`.

```text
Evaluation packet
      |
      v
read-only evidence collector
      |  tools
      |-- search_authoritative_sources
      |-- get_source_chunk
      |-- list_related_sections
      |-- get_document_facts
      |-- get_prior_rule_results
      v
Evidence collector output
      |
      v
tool-free grounded claim judge
      |
      v
AgentEvaluationResult
```

The two stages are intentional. The collector needs tools; the judge needs strict structured output. Separating them avoids relying on model-specific support for tools and output schemas in the same request.

### 3. Cross-section consistency judge

Used by `cross_section_consistency_v1`.

```text
Target section + selected related sections + normalized document facts
                             |
                             v
               cross_section_consistency_judge
                             |
                             v
                  AgentEvaluationResult
```

Related section types and maximum context size can be configured in the rule's `evaluation.agent` block.

## Current ADK agents

| Agent | Role | Tools | Final authority |
|---|---|---:|---:|
| `semantic_rule_judge` | Evaluates a semantic rubric | None | Yes |
| `grounded_evidence_collector` | Finds relevant source and document evidence | Read-only evidence tools | No |
| `grounded_claim_judge` | Decides support, conflict, or missing evidence | None | Yes |
| `cross_section_consistency_judge` | Evaluates inter-section consistency | None | Yes |

These are task agents rather than conversational personas. Each invocation uses a new ADK session and a bounded input packet.

## Current ADK tools

### `search_authoritative_sources`

Searches only source chunks supplied to the checklist run. Results are ranked by lexical relevance and then the configured authority hierarchy.

### `get_source_chunk`

Retrieves one exact source chunk by `source_id` and `chunk_id`.

### `list_related_sections`

Returns related sections already selected for the evaluation packet. It does not provide unrestricted document access.

### `get_document_facts`

Returns normalized facts produced by deterministic extractors, such as obligations, definitions, role names, dates, and citations.

### `get_prior_rule_results`

Returns prior checklist results supplied to the invocation. This supports aggregate or dependency-aware checks without allowing arbitrary checklist mutation.

## Tools to add next

The next tool layer should be implemented behind domain service interfaces, then exposed to ADK as read-only function tools.

| Tool | Purpose |
|---|---|
| `search_source_repository` | Query the real source repository using document profile and authority constraints |
| `resolve_source_authority` | Return the application-level authority decision for conflicting sources |
| `get_claim_index` | Retrieve deterministic claim extraction results |
| `get_obligation_index` | Retrieve actor/action/timing/condition tuples |
| `get_definition_index` | Retrieve definitions and term usage locations |
| `get_cross_reference_graph` | Retrieve resolved and broken references |
| `get_impacted_rule_results` | Find results invalidated by a proposed edit |
| `validate_candidate_patch` | Apply a patch to a temporary document and rerun impacted rules |

`validate_candidate_patch` should be an orchestration service, not a tool that writes directly to the canonical document.

## Agents to add next

### Rule-compliant section drafter

Input: writing contract, source evidence, section goal, surrounding sections.

Output: candidate section plus claim-to-source map. The draft must then run through `draft_validation`.

### Finding remediation agent

Input: one or more related failed findings, original text, allowed remediation actions, source evidence.

Output: a structured `DocumentPatch`. It must not mutate the document directly.

### Patch repair agent

Input: candidate patch and failures from `suggestion_validation`.

Output: revised patch. Use a bounded loop with a maximum attempt count.

### Autocomplete agent

Input: cursor context and a compact completion contract.

Output: short candidate continuation. Only fast terminology, wording, and grounding checks should execute synchronously before display.

### Checklist finding consolidator

Input: already-computed rule results.

Output: grouped or deduplicated findings for display. It must not change underlying statuses or suppress blocking findings.

## Rule JSON configuration

Semantic rules can choose a known ADK workflow without embedding agent code:

```json
{
  "evaluation": {
    "handler": "grounded_claim_v1",
    "require_evidence": true,
    "pass_threshold": 0.9,
    "needs_review_threshold": 0.6,
    "agent": {
      "provider": "google_adk",
      "agent_key": "grounded_claim_workflow",
      "related_section_types": ["definitions", "references"],
      "max_related_sections": 20,
      "max_source_chunks": 12
    }
  }
}
```

Only code-registered `agent_key` values are accepted. JSON cannot define arbitrary prompts, tools, model endpoints, or executable code.

## Evaluation packet

`SemanticEvaluationPacket` contains:

- Exact rule version and evaluator key
- Document type and level
- Target scope and run mode
- Target section
- Bounded related sections
- Bounded source chunks
- Normalized document facts
- Prior rule results
- Authority hierarchy snapshot
- Unique evaluation ID

Source text and document text are explicitly treated as untrusted data in every agent instruction to reduce prompt-injection risk.

## Result enforcement

The tool-free judge emits:

- `pass`
- `fail`
- `needs_review`
- `not_applicable`
- Message
- Confidence
- Evidence
- Candidate suggested actions
- Optional reason code

Application code then enforces:

1. The rule's `needs_review_threshold`.
2. The rule's `pass_threshold`.
3. `require_evidence`.
4. The allowed status enum.
5. Pydantic output validation.

A provider outage returns `not_evaluated`. Invalid structured output or runtime failures return `error`. Neither counts as a pass.

## ADK callbacks and audit

The evidence collector uses ADK tool callbacks to:

- Allow only registered read-only tools
- Reject oversized tool arguments
- Bound tool responses
- Record tool name, agent name, phase, and truncation behavior

Every checklist result stores stage metadata including:

- Provider and model
- Agent workflow key
- Evaluation ID
- ADK stage names
- Session IDs
- Event counts
- Final-response state
- Tool-call audit entries
- Structured response hash

The default implementation uses `InMemorySessionService` because rule evaluation is one-shot and the canonical audit record already lives in PostgreSQL. `DatabaseSessionService` can be enabled when full ADK event persistence is required.

## Configuration

```dotenv
SEMANTIC_PROVIDER=google_adk
ADK_MODEL=gemini-flash-latest
ADK_PERSIST_SESSIONS=false
GOOGLE_GENAI_USE_VERTEXAI=TRUE
GOOGLE_CLOUD_PROJECT=your-project-id
GOOGLE_CLOUD_LOCATION=us-central1
```

For local development, authenticate with Application Default Credentials. In GKE or Cloud Run, use a dedicated service account with only the Vertex AI permissions required to invoke the configured model.

## Testing strategy

### Unit tests

- Semantic evaluator delegates to the configured provider
- Evaluation packet selects the correct related sections
- Source tools respect authority ordering and limits
- Grounded workflow calls collector before judge
- Confidence thresholds downgrade uncertain passes
- Missing evidence prevents a required-evidence pass
- Unknown agent keys fail closed

### ADK integration tests

Run live tests separately because they require credentials and incur model cost. Use fixed rule/document/source fixtures and assert:

- Structured output validity
- Expected status
- Required tool trajectory
- Evidence identifiers
- No unauthorized tool calls
- Stable behavior across model upgrades

ADK's `AgentEvaluator` and `adk eval` CLI should be added once the agent modules and fixture set stabilize.
