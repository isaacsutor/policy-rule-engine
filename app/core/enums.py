from enum import StrEnum


class RuleStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    DEPRECATED = "deprecated"
    RETIRED = "retired"


class RuleSeverity(StrEnum):
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class TargetScope(StrEnum):
    DOCUMENT = "document"
    SECTION = "section"


class EvaluationStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    NEEDS_REVIEW = "needs_review"
    NOT_APPLICABLE = "not_applicable"
    NOT_EVALUATED = "not_evaluated"
    ERROR = "error"


class ResultDisposition(StrEnum):
    OPEN = "open"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    FIXED = "fixed"
    WAIVED = "waived"
    DEFERRED = "deferred"
    STALE = "stale"


class RunMode(StrEnum):
    FULL = "full"
    SECTION = "section"
    INCREMENTAL = "incremental"
    DRAFT_VALIDATION = "draft_validation"
    SUGGESTION_VALIDATION = "suggestion_validation"
    AUTOCOMPLETE = "autocomplete"
    RELEASE_GATE = "release_gate"


class RunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class RuleCapability(StrEnum):
    REVIEW = "review"
    DRAFT = "draft"
    SUGGEST = "suggest"
    AUTOCOMPLETE = "autocomplete"
    AUTO_FIX = "auto_fix"


class WritingMode(StrEnum):
    SCRATCH = "scratch"
    REVISION = "revision"


class WritingStatus(StrEnum):
    PENDING = "pending"
    RESEARCHING = "researching"
    DRAFTING = "drafting"
    VALIDATING = "validating"
    COMPLETED = "completed"
    NEEDS_REVIEW = "needs_review"
    FAILED = "failed"


class ResearchScope(StrEnum):
    KNOWLEDGE_BASE = "knowledge_base"
    PROVIDED_MATERIALS = "provided_materials"
    BOTH = "both"


class PatchOperationType(StrEnum):
    REPLACE = "replace"
    INSERT_BEFORE = "insert_before"
    INSERT_AFTER = "insert_after"
    APPEND = "append"
    DELETE = "delete"


class AssistanceType(StrEnum):
    AUTOCOMPLETE = "autocomplete"
    REMEDIATION = "remediation"


class AssistanceStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    NEEDS_REVIEW = "needs_review"
    BLOCKED = "blocked"
    FAILED = "failed"


class RemediationStrategy(StrEnum):
    MINIMAL = "minimal"
    BALANCED = "balanced"
    COMPREHENSIVE = "comprehensive"
