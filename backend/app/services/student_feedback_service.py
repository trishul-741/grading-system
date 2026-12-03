"""Deterministic, privacy-safe feedback bound to an immutable final grade."""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from app.models.final_grade import FinalGrade
from app.models.llm_grading import LLMGradingRun
from app.models.objective_grading import ObjectiveGradingRun


FEEDBACK_POLICY_VERSION = "student-feedback-13a-v1"


class StudentFeedbackError(ValueError):
    """Raised when a final grade or its selected evidence cannot support feedback."""


@dataclass(frozen=True)
class ObjectiveOutcomeSummary:
    total_tests: int
    passed_tests: int
    failed_tests: int

    @property
    def summary(self) -> str:
        return (
            f"Automated tests: {self.passed_tests} passed, "
            f"{self.failed_tests} failed out of {self.total_tests}."
        )


@dataclass(frozen=True)
class StudentSafeFeedback:
    """Internal snapshot; student serializers should expose only approved fields."""

    final_grade_id: UUID
    assignment_id: UUID
    submission_id: UUID
    objective_run_id: UUID | None
    llm_run_id: UUID | None
    final_percentage: Decimal
    summary: str
    objective_summary: ObjectiveOutcomeSummary | None
    policy_version: str = FEEDBACK_POLICY_VERSION


def _snapshot_run_id(value: object) -> UUID:
    try:
        return value if isinstance(value, UUID) else UUID(str(value))
    except (AttributeError, TypeError, ValueError):
        raise StudentFeedbackError("Final-grade component identity is invalid") from None


def _matching_component(
    final_grade: FinalGrade,
    source: str,
    selected_run_id: UUID | None,
) -> dict[str, object] | None:
    components = final_grade.component_breakdown
    if not isinstance(components, list):
        raise StudentFeedbackError("Final-grade component snapshot is invalid")

    matches = [
        item for item in components
        if isinstance(item, dict) and item.get("source") == source
    ]
    if selected_run_id is None:
        if matches:
            raise StudentFeedbackError("Final-grade component selection is inconsistent")
        return None
    if len(matches) != 1 or _snapshot_run_id(matches[0].get("run_id")) != selected_run_id:
        raise StudentFeedbackError("Final-grade component selection is inconsistent")
    return matches[0]


def _validate_component_set(final_grade: FinalGrade) -> None:
    components = final_grade.component_breakdown
    if not isinstance(components, list):
        raise StudentFeedbackError("Final-grade component snapshot is invalid")

    expected = {
        source
        for source, run_id in (
            ("OBJECTIVE", final_grade.objective_run_id),
            ("LLM", final_grade.llm_run_id),
        )
        if run_id is not None
    }
    found: set[str] = set()
    for component in components:
        if not isinstance(component, dict) or component.get("source") not in {"OBJECTIVE", "LLM"}:
            raise StudentFeedbackError("Final-grade component snapshot is invalid")
        source = component["source"]
        if source in found:
            raise StudentFeedbackError("Final-grade component snapshot is duplicated")
        found.add(source)
    if found != expected:
        raise StudentFeedbackError("Final-grade component selection is inconsistent")


def _validate_run_identity(
    run: ObjectiveGradingRun | LLMGradingRun | None,
    *,
    selected_run_id: UUID | None,
    assignment_id: UUID,
    submission_id: UUID,
    source: str,
) -> None:
    if selected_run_id is None:
        if run is not None:
            raise StudentFeedbackError(f"Unexpected {source} grading run")
        return
    if source == "objective" and not isinstance(run, ObjectiveGradingRun):
        raise StudentFeedbackError("Selected objective grading run is missing or incompatible")
    if source == "LLM" and not isinstance(run, LLMGradingRun):
        raise StudentFeedbackError("Selected LLM grading run is missing or incompatible")
    if (
        run is None
        or run.id != selected_run_id
        or run.assignment_id != assignment_id
        or run.submission_id != submission_id
    ):
        raise StudentFeedbackError(f"Selected {source} grading run is missing or incompatible")


def _objective_summary(
    final_grade: FinalGrade,
    run: ObjectiveGradingRun | None,
) -> ObjectiveOutcomeSummary | None:
    component = _matching_component(final_grade, "OBJECTIVE", final_grade.objective_run_id)
    if component is None:
        return None
    if run is None or not isinstance(component.get("objective_counts"), dict):
        raise StudentFeedbackError("Objective outcome evidence is missing")

    counts = component["objective_counts"]
    total = counts.get("total_tests")
    passed = counts.get("passed_tests")
    failed = counts.get("failed_tests")
    values = (total, passed, failed)
    try:
        component_score = Decimal(str(component.get("score_percentage")))
    except (ArithmeticError, TypeError, ValueError):
        raise StudentFeedbackError("Objective grading score is inconsistent") from None
    if (
        any(type(value) is not int for value in values)
        or total <= 0
        or passed < 0
        or failed < 0
        or passed + failed != total
        or not component_score.is_finite()
        or not Decimal("0") <= component_score <= Decimal("100")
    ):
        raise StudentFeedbackError("Objective outcome snapshot is incomplete or inconsistent")
    return ObjectiveOutcomeSummary(total, passed, failed)


def _validate_llm_component(final_grade: FinalGrade, run: LLMGradingRun | None) -> None:
    component = _matching_component(final_grade, "LLM", final_grade.llm_run_id)
    if component is None:
        return
    if (
        run is None
        or not isinstance(component.get("llm_scores"), dict)
        or not isinstance(component["llm_scores"].get("criteria"), list)
        or not component["llm_scores"]["criteria"]
    ):
        raise StudentFeedbackError("LLM grading evidence is missing or incomplete")


def _validate_evidence_snapshot(final_grade: FinalGrade) -> None:
    snapshot = final_grade.evidence_snapshot
    expected_sources = {
        source
        for source, run_id in (
            ("OBJECTIVE", final_grade.objective_run_id),
            ("LLM", final_grade.llm_run_id),
        )
        if run_id is not None
    }
    decisions = snapshot.get("source_decisions") if isinstance(snapshot, dict) else None
    if (
        not isinstance(snapshot, dict)
        or snapshot.get("outcome") != "SUFFICIENT_EVIDENCE"
        or not isinstance(decisions, list)
        or not decisions
        or snapshot.get("criterion_insufficiencies") != []
    ):
        raise StudentFeedbackError("Final-grade evidence snapshot is insufficient or malformed")

    found_sources: set[str] = set()
    for decision in decisions:
        if (
            not isinstance(decision, dict)
            or decision.get("source") not in {"OBJECTIVE", "LLM"}
            or decision.get("outcome") != "SUFFICIENT_EVIDENCE"
            or decision.get("failure_category") is not None
        ):
            raise StudentFeedbackError("Final-grade evidence includes unsupported outcomes")
        source = decision["source"]
        if source in found_sources:
            raise StudentFeedbackError("Final-grade evidence source is duplicated")
        found_sources.add(source)
    if found_sources != expected_sources:
        raise StudentFeedbackError("Final-grade evidence sources do not match selected runs")


def build_student_safe_feedback(
    final_grade: FinalGrade,
    *,
    objective_run: ObjectiveGradingRun | None,
    llm_run: LLMGradingRun | None,
) -> StudentSafeFeedback:
    """Build fixed-template feedback from evidence captured at finalization.

    Current run contents are not reassessed: the final-grade snapshot is the
    point-in-time source. Raw execution output, test identifiers, rubric
    details, generated LLM text, and human-review rationale are never copied.
    """
    if not isinstance(final_grade, FinalGrade):
        raise StudentFeedbackError("A persisted final-grade record is required")
    if (
        not isinstance(final_grade.id, UUID)
        or not isinstance(final_grade.assignment_id, UUID)
        or not isinstance(final_grade.submission_id, UUID)
        or (
            final_grade.objective_run_id is not None
            and not isinstance(final_grade.objective_run_id, UUID)
        )
        or (
            final_grade.llm_run_id is not None
            and not isinstance(final_grade.llm_run_id, UUID)
        )
    ):
        raise StudentFeedbackError("Final-grade identity is invalid")
    if (
        not isinstance(final_grade.final_percentage, Decimal)
        or not final_grade.final_percentage.is_finite()
        or not Decimal("0") <= final_grade.final_percentage <= Decimal("100")
        or final_grade.final_percentage != final_grade.final_percentage.quantize(Decimal("0.01"))
    ):
        raise StudentFeedbackError("Final-grade percentage is invalid")
    _validate_component_set(final_grade)
    _validate_evidence_snapshot(final_grade)
    _validate_run_identity(
        objective_run,
        selected_run_id=final_grade.objective_run_id,
        assignment_id=final_grade.assignment_id,
        submission_id=final_grade.submission_id,
        source="objective",
    )
    _validate_run_identity(
        llm_run,
        selected_run_id=final_grade.llm_run_id,
        assignment_id=final_grade.assignment_id,
        submission_id=final_grade.submission_id,
        source="LLM",
    )
    objective = _objective_summary(final_grade, objective_run)
    _validate_llm_component(final_grade, llm_run)

    return StudentSafeFeedback(
        final_grade_id=final_grade.id,
        assignment_id=final_grade.assignment_id,
        submission_id=final_grade.submission_id,
        objective_run_id=final_grade.objective_run_id,
        llm_run_id=final_grade.llm_run_id,
        final_percentage=final_grade.final_percentage,
        summary=f"Final grade: {final_grade.final_percentage:.2f}%.",
        objective_summary=objective,
    )
