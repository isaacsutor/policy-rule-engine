from app.core.enums import EvaluationStatus
from app.domain.schemas.checklist import ChecklistSummary


def test_summary_counts_statuses_and_blocking_failures() -> None:
    summary = ChecklistSummary.from_statuses(
        [
            EvaluationStatus.PASS,
            EvaluationStatus.PASS,
            EvaluationStatus.FAIL,
            EvaluationStatus.NEEDS_REVIEW,
        ],
        blocking_failures=1,
    )
    assert summary.total == 4
    assert summary.counts["pass"] == 2
    assert summary.blocking_failures == 1
    assert summary.pass_rate == 0.6667
