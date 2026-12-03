"""Read-only, owner-scoped access to released final grades."""

from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth.authorization import authenticated_actor
from app.enums import UserRole
from app.models.final_grade import FinalGrade
from app.models.grade_release import GradeRelease
from app.models.submission import Submission
from app.models.user import User
from app.reliability.evidence import EvidenceSource
from app.schemas.student_grade import (
    StudentObjectiveSummaryResponse,
    StudentReleasedGradeResponse,
)
from app.services.student_feedback_service import FEEDBACK_POLICY_VERSION


_NOT_FOUND = "Released grade not found"
_FEEDBACK_SNAPSHOT_KEYS = {
    "final_grade_id",
    "policy_version",
    "final_percentage",
    "summary",
    "objective_summary",
}
_OBJECTIVE_SUMMARY_KEYS = {
    "total_tests",
    "passed_tests",
    "failed_tests",
    "summary",
}


def _not_found() -> None:
    raise HTTPException(404, _NOT_FOUND)


def _selected_run_id(value: object) -> UUID:
    try:
        return value if isinstance(value, UUID) else UUID(str(value))
    except (AttributeError, TypeError, ValueError):
        _not_found()


def _component_counts(final_grade: FinalGrade) -> tuple[int, int, int] | None:
    components = final_grade.component_breakdown
    if not isinstance(components, list):
        _not_found()

    expected_sources = {
        source
        for source, run_id in (
            (EvidenceSource.OBJECTIVE.value, final_grade.objective_run_id),
            (EvidenceSource.LLM.value, final_grade.llm_run_id),
        )
        if run_id is not None
    }
    found_sources: set[str] = set()
    objective_counts = None
    for component in components:
        if not isinstance(component, dict):
            _not_found()
        source = component.get("source")
        if not isinstance(source, str) or source not in {
            EvidenceSource.OBJECTIVE.value,
            EvidenceSource.LLM.value,
        }:
            _not_found()
        if source in found_sources:
            _not_found()
        found_sources.add(source)
        expected_run_id = (
            final_grade.objective_run_id
            if source == EvidenceSource.OBJECTIVE.value
            else final_grade.llm_run_id
        )
        if expected_run_id is None or _selected_run_id(component.get("run_id")) != expected_run_id:
            _not_found()

        if source == EvidenceSource.OBJECTIVE.value:
            counts = component.get("objective_counts")
            if not isinstance(counts, dict):
                _not_found()
            try:
                total = counts["total_tests"]
                passed = counts["passed_tests"]
                failed = counts["failed_tests"]
                score = Decimal(str(component.get("score_percentage")))
            except (ArithmeticError, AttributeError, KeyError, TypeError, ValueError):
                _not_found()
            if (
                set(counts) != {"total_tests", "passed_tests", "failed_tests"}
                or any(type(value) is not int for value in (total, passed, failed))
                or total <= 0
                or passed < 0
                or failed < 0
                or passed + failed != total
                or not score.is_finite()
                or not Decimal("0") <= score <= Decimal("100")
            ):
                _not_found()
            objective_counts = (total, passed, failed)
        else:
            scores = component.get("llm_scores")
            criteria = scores.get("criteria") if isinstance(scores, dict) else None
            if not isinstance(criteria, list) or not criteria:
                _not_found()

    if found_sources != expected_sources:
        _not_found()
    return objective_counts


def _validate_evidence_snapshot(final_grade: FinalGrade) -> None:
    snapshot = final_grade.evidence_snapshot
    if not isinstance(snapshot, dict):
        _not_found()
    decisions = snapshot.get("source_decisions")
    expected_sources = {
        source
        for source, run_id in (
            (EvidenceSource.OBJECTIVE.value, final_grade.objective_run_id),
            (EvidenceSource.LLM.value, final_grade.llm_run_id),
        )
        if run_id is not None
    }
    if (
        snapshot.get("outcome") != "SUFFICIENT_EVIDENCE"
        or snapshot.get("criterion_insufficiencies") != []
        or not isinstance(decisions, list)
        or not decisions
    ):
        _not_found()
    found_sources: set[str] = set()
    for decision in decisions:
        if not isinstance(decision, dict):
            _not_found()
        source = decision.get("source")
        if (
            not isinstance(source, str)
            or source not in {EvidenceSource.OBJECTIVE.value, EvidenceSource.LLM.value}
            or decision.get("outcome") != "SUFFICIENT_EVIDENCE"
            or decision.get("failure_category") is not None
            or source in found_sources
        ):
            _not_found()
        found_sources.add(source)
    if found_sources != expected_sources:
        _not_found()


def _student_response(
    assignment_id: UUID,
    submission_id: UUID,
    final_grade: FinalGrade,
    release: GradeRelease,
) -> StudentReleasedGradeResponse:
    percentage = final_grade.final_percentage
    if (
        not isinstance(percentage, Decimal)
        or not percentage.is_finite()
        or not Decimal("0") <= percentage <= Decimal("100")
        or percentage != percentage.quantize(Decimal("0.01"))
    ):
        _not_found()
    _validate_evidence_snapshot(final_grade)
    counts = _component_counts(final_grade)

    snapshot = release.feedback_snapshot
    if (
        not isinstance(snapshot, dict)
        or set(snapshot) != _FEEDBACK_SNAPSHOT_KEYS
        or release.final_grade_id != final_grade.id
        or release.assignment_id != assignment_id
        or release.submission_id != submission_id
        or release.feedback_policy_version != FEEDBACK_POLICY_VERSION
        or snapshot.get("final_grade_id") != str(final_grade.id)
        or snapshot.get("policy_version") != FEEDBACK_POLICY_VERSION
        or not isinstance(snapshot.get("final_percentage"), str)
        or not isinstance(snapshot.get("summary"), str)
        or snapshot["final_percentage"] != format(percentage, ".2f")
        or snapshot["summary"] != f"Final grade: {percentage:.2f}%."
    ):
        _not_found()

    stored_objective = snapshot.get("objective_summary")
    objective_response = None
    if counts is None:
        if stored_objective is not None:
            _not_found()
    else:
        if not isinstance(stored_objective, dict) or set(stored_objective) != _OBJECTIVE_SUMMARY_KEYS:
            _not_found()
        total, passed, failed = counts
        expected_summary = f"Automated tests: {passed} passed, {failed} failed out of {total}."
        if (
            stored_objective.get("total_tests") != total
            or stored_objective.get("passed_tests") != passed
            or stored_objective.get("failed_tests") != failed
            or type(stored_objective.get("total_tests")) is not int
            or type(stored_objective.get("passed_tests")) is not int
            or type(stored_objective.get("failed_tests")) is not int
            or stored_objective.get("summary") != expected_summary
        ):
            _not_found()
        objective_response = StudentObjectiveSummaryResponse(
            total_tests=total,
            passed_tests=passed,
            failed_tests=failed,
            summary=expected_summary,
        )

    return StudentReleasedGradeResponse(
        assignment_id=assignment_id,
        submission_id=submission_id,
        final_percentage=percentage,
        feedback=snapshot["summary"],
        objective_summary=objective_response,
    )


def get_student_released_grade(
    db: Session,
    assignment_id: UUID,
    submission_id: UUID,
    *,
    actor: User,
) -> StudentReleasedGradeResponse:
    """Return only the authenticated student's released grade and safe feedback."""
    current_actor = authenticated_actor(db, actor)
    if current_actor.role != UserRole.STUDENT:
        raise HTTPException(403, "Student access is required")
    if not isinstance(assignment_id, UUID) or not isinstance(submission_id, UUID):
        _not_found()

    try:
        statement = (
            select(Submission, FinalGrade, GradeRelease)
            .join(
                FinalGrade,
                (FinalGrade.assignment_id == Submission.assignment_id)
                & (FinalGrade.submission_id == Submission.id),
            )
            .join(
                GradeRelease,
                (GradeRelease.final_grade_id == FinalGrade.id)
                & (GradeRelease.assignment_id == FinalGrade.assignment_id)
                & (GradeRelease.submission_id == FinalGrade.submission_id),
            )
            .where(
                Submission.assignment_id == assignment_id,
                Submission.id == submission_id,
                Submission.student_id == current_actor.id,
                FinalGrade.assignment_id == assignment_id,
                FinalGrade.submission_id == submission_id,
                GradeRelease.assignment_id == assignment_id,
                GradeRelease.submission_id == submission_id,
            )
            .execution_options(autoflush=False, populate_existing=True)
        )
        with db.no_autoflush:
            row = db.execute(statement).one_or_none()
        if row is None:
            _not_found()
        final_grade, release = row[1], row[2]
        return _student_response(assignment_id, submission_id, final_grade, release)
    except HTTPException:
        raise
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(503, "Released grade storage is unavailable") from None
