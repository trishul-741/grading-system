"""Transactional, authorized publication of immutable final grades."""

import hashlib
import json
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth.authorization import (
    authenticated_actor,
    require_assignment_manage,
)
from app.enums import UserRole
from app.grading.enums import RunStatus
from app.grading.errors import GradingError
from app.models.escalation import EscalationCase
from app.models.escalation_review import (
    EscalationReviewEvent,
    EscalationReviewSubmission,
)
from app.models.final_grade import FinalGrade
from app.models.grade_release import GradeRelease
from app.models.llm_grading import LLMGradingRun
from app.models.objective_grading import ObjectiveGradingRun
from app.models.submission import Submission
from app.models.user import User
from app.reliability.evidence import DECISION_CONTRACT_VERSION, EvidenceSource
from app.reliability.escalation import ESCALATION_CONTRACT_VERSION
from app.reliability.human_review import (
    REVIEW_DECISION_CONTRACT_VERSION,
    HumanReviewOutcome,
    ReviewState,
    derive_review_state,
)
from app.services.grading_configuration import lock_assignment_configuration
from app.services.grading_work import has_active_grading_work
from app.services.student_feedback_service import (
    FEEDBACK_POLICY_VERSION,
    StudentFeedbackError,
    build_student_safe_feedback,
)


def get_grade_release(db: Session, assignment_id: UUID, submission_id: UUID, *, actor: User) -> GradeRelease:
    """Read the persisted release receipt within assignment-manager scope."""
    try:
        require_assignment_manage(db, assignment_id, actor)
        release = db.scalar(select(GradeRelease).where(
            GradeRelease.assignment_id == assignment_id,
            GradeRelease.submission_id == submission_id,
        ))
        if release is None:
            raise HTTPException(404, "Grade has not been released")
        return release
    except SQLAlchemyError:
        _fail("RELEASE_STORAGE_UNAVAILABLE", "Grade release storage is unavailable", 503)


RELEASE_POLICY_VERSION = "grade-release-13b-v1"
_MAX_APPLICABLE_REVIEW_CASES = 50
_REVIEW_REASON_CODES = {
    "REQUIRED_CRITERION_EVIDENCE_INSUFFICIENT",
    "LLM_CRITERION_EVIDENCE_INSUFFICIENT",
}


class GradeReleaseWorkflowError(GradingError):
    """Sanitized release error with a stable machine-readable reason code."""

    def __init__(self, status_code: int, reason_code: str, detail: str) -> None:
        super().__init__(status_code, detail)
        self.reason_code = reason_code


def _fail(reason_code: str, detail: str, status_code: int = 409) -> None:
    raise GradeReleaseWorkflowError(status_code, reason_code, detail)


def _request_fingerprint(
    assignment_id: UUID,
    submission_id: UUID,
    final_grade_id: UUID,
) -> str:
    payload = {
        "assignment_id": str(assignment_id),
        "submission_id": str(submission_id),
        "final_grade_id": str(final_grade_id),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def _llm_criterion_ids(final_grade: FinalGrade) -> set[UUID]:
    if final_grade.llm_run_id is None:
        return set()
    components = final_grade.component_breakdown
    if not isinstance(components, list):
        _fail("REVIEW_APPLICABILITY_UNPROVABLE", "Final-grade evidence cannot establish review applicability")
    llm_components = [
        item for item in components
        if isinstance(item, dict) and item.get("source") == EvidenceSource.LLM.value
    ]
    try:
        if len(llm_components) != 1:
            raise ValueError
        criteria = llm_components[0]["llm_scores"]["criteria"]
        if not isinstance(criteria, list) or not criteria:
            raise ValueError
        ids = [UUID(item["criterion_id"]) for item in criteria]
        if len(set(ids)) != len(ids):
            raise ValueError
        return set(ids)
    except (AttributeError, KeyError, TypeError, ValueError):
        _fail("REVIEW_APPLICABILITY_UNPROVABLE", "Final-grade evidence cannot establish review applicability")


def _case_declarations(case: EscalationCase) -> tuple[set[EvidenceSource], set[UUID]]:
    try:
        if not isinstance(case.required_sources, list) or not case.required_sources:
            raise ValueError
        sources = {EvidenceSource(value) for value in case.required_sources}
        if (
            len(sources) != len(case.required_sources)
            or EvidenceSource.LLM not in sources
            or not isinstance(case.required_criteria, list)
            or not case.required_criteria
        ):
            raise ValueError
        criteria = {UUID(value) for value in case.required_criteria}
        if (
            len(criteria) != len(case.required_criteria)
            or case.evidence_outcome != "INSUFFICIENT_EVIDENCE"
            or case.recommendation != "HUMAN_REVIEW_CANDIDATE"
            or not isinstance(case.reason_codes, list)
            or not _REVIEW_REASON_CODES.issubset(case.reason_codes)
            or case.evidence_contract_version != DECISION_CONTRACT_VERSION
            or case.recommendation_contract_version != ESCALATION_CONTRACT_VERSION
            or not isinstance(case.selected_llm_run_id, UUID)
            or (
                EvidenceSource.OBJECTIVE in sources
                and not isinstance(case.selected_objective_run_id, UUID)
            )
            or (
                EvidenceSource.OBJECTIVE not in sources
                and case.selected_objective_run_id is not None
            )
        ):
            raise ValueError
        return sources, criteria
    except (AttributeError, TypeError, ValueError):
        _fail("REVIEW_APPLICABILITY_UNPROVABLE", "Human-review applicability cannot be established reliably")


def _review_events(db: Session, case_id: UUID) -> list[EscalationReviewEvent]:
    return list(db.scalars(
        select(EscalationReviewEvent)
        .where(EscalationReviewEvent.case_id == case_id)
        .order_by(EscalationReviewEvent.sequence)
        .with_for_update()
        .execution_options(autoflush=False, populate_existing=True)
    ))


def _applicable_reviews(
    db: Session,
    *,
    final_grade: FinalGrade,
) -> list[dict[str, object]]:
    cases = list(db.scalars(
        select(EscalationCase)
        .where(
            EscalationCase.assignment_id == final_grade.assignment_id,
            EscalationCase.submission_id == final_grade.submission_id,
            EscalationCase.selected_llm_run_id == final_grade.llm_run_id,
        )
        .order_by(EscalationCase.created_at, EscalationCase.id)
        .limit(_MAX_APPLICABLE_REVIEW_CASES + 1)
        .with_for_update()
        .execution_options(autoflush=False, populate_existing=True)
    ))
    if len(cases) > _MAX_APPLICABLE_REVIEW_CASES:
        _fail("REVIEW_HISTORY_UNSUPPORTED", "Applicable review history exceeds the release limit")
    selected_llm_criteria: set[UUID] | None = None
    snapshots: list[dict[str, object]] = []

    for case in cases:
        sources, required_criteria = _case_declarations(case)
        if selected_llm_criteria is None:
            selected_llm_criteria = _llm_criterion_ids(final_grade)
        if (
            not required_criteria.intersection(selected_llm_criteria)
            or not required_criteria.issubset(selected_llm_criteria)
        ):
            _fail("REVIEW_APPLICABILITY_UNPROVABLE", "Human-review applicability cannot be established reliably")
        if (
            EvidenceSource.OBJECTIVE in sources
            and case.selected_objective_run_id != final_grade.objective_run_id
        ):
            _fail("REVIEW_APPLICABILITY_UNPROVABLE", "Human-review applicability cannot be established reliably")

        events = _review_events(db, case.id)
        try:
            workflow = derive_review_state(events)
        except (AttributeError, TypeError, ValueError):
            _fail("REVIEW_HISTORY_INVALID", "Applicable human-review history is invalid")
        snapshot: dict[str, object] = {
            "case_id": str(case.id),
            "workflow_state": workflow.state.value,
            "selected_objective_run_id": (
                str(case.selected_objective_run_id)
                if case.selected_objective_run_id is not None
                else None
            ),
            "selected_llm_run_id": str(case.selected_llm_run_id),
            "outcome": None,
        }
        if workflow.state != ReviewState.RESOLVED:
            _fail("APPLICABLE_REVIEW_NOT_RESOLVED", "An applicable human-review case is unresolved")
        if workflow.review_submission_id is None or workflow.reviewer_id is None:
            _fail("REVIEW_HISTORY_INVALID", "Applicable human-review history is invalid")

        review = db.scalar(
            select(EscalationReviewSubmission)
            .where(
                EscalationReviewSubmission.id == workflow.review_submission_id,
                EscalationReviewSubmission.case_id == case.id,
            )
            .with_for_update()
            .execution_options(autoflush=False, populate_existing=True)
        )
        try:
            record_criteria = tuple(UUID(value) for value in review.criterion_ids)
            valid = (
                review is not None
                and review.reviewer_id == workflow.reviewer_id
                and review.selected_objective_run_id == case.selected_objective_run_id
                and review.selected_llm_run_id == case.selected_llm_run_id
                and set(record_criteria) == required_criteria
                and review.decision_contract_version == REVIEW_DECISION_CONTRACT_VERSION
                and isinstance(review.rationale, str)
                and 1 <= len(review.rationale.strip()) <= 4000
            )
            outcome = HumanReviewOutcome(review.outcome) if valid else None
        except (AttributeError, TypeError, ValueError):
            valid = False
            outcome = None
        if not valid or outcome is None:
            _fail("REVIEW_RECORD_INVALID", "Applicable human-review record is invalid")
        if outcome != HumanReviewOutcome.EVIDENCE_SUFFICIENT:
            _fail("APPLICABLE_REVIEW_ADVERSE", "An applicable adverse human-review finding blocks release")
        snapshot["outcome"] = outcome.value
        snapshots.append(snapshot)
    return snapshots


def _feedback_snapshot(feedback) -> dict[str, object]:
    objective = feedback.objective_summary
    return {
        "final_grade_id": str(feedback.final_grade_id),
        "policy_version": feedback.policy_version,
        "final_percentage": format(feedback.final_percentage, ".2f"),
        "summary": feedback.summary,
        "objective_summary": (
            {
                "total_tests": objective.total_tests,
                "passed_tests": objective.passed_tests,
                "failed_tests": objective.failed_tests,
                "summary": objective.summary,
            }
            if objective is not None
            else None
        ),
    }


def release_persisted_grade(
    db: Session,
    assignment_id: UUID,
    submission_id: UUID,
    final_grade_id: UUID,
    *,
    actor: User,
) -> GradeRelease:
    """Release one explicitly identified final grade in a single transaction."""
    if not all(isinstance(value, UUID) for value in (assignment_id, submission_id, final_grade_id)):
        _fail("RELEASE_IDENTITY_INVALID", "Assignment, submission, and final-grade IDs must be UUIDs", 422)
    if db.new or db.dirty or db.deleted:
        _fail("SESSION_NOT_CLEAN", "Grade release requires a session with no pending changes")

    fingerprint = _request_fingerprint(assignment_id, submission_id, final_grade_id)
    try:
        require_assignment_manage(db, assignment_id, actor)
        current_actor = authenticated_actor(db, actor)
        assignment = lock_assignment_configuration(db, assignment_id)
        require_assignment_manage(db, assignment.id, current_actor)
        if current_actor.role not in {UserRole.INSTRUCTOR, UserRole.ADMIN}:
            raise HTTPException(403, "Instructor permission is required")

        existing = db.scalar(
            select(GradeRelease)
            .where(
                GradeRelease.assignment_id == assignment_id,
                GradeRelease.submission_id == submission_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if existing is not None:
            if (
                existing.final_grade_id != final_grade_id
                or existing.request_fingerprint != fingerprint
            ):
                _fail("GRADE_RELEASE_CONFLICT", "A different release already exists for this submission")
            submission = db.scalar(
                select(Submission)
                .where(
                    Submission.id == submission_id,
                    Submission.assignment_id == assignment_id,
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if submission is None or submission.status != "GRADED":
                _fail("GRADE_RELEASE_STATE_INVALID", "The released submission is not in the expected state")
            db.commit()
            db.refresh(existing)
            return existing

        final_grade = db.scalar(
            select(FinalGrade)
            .where(
                FinalGrade.id == final_grade_id,
                FinalGrade.assignment_id == assignment_id,
                FinalGrade.submission_id == submission_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if final_grade is None:
            _fail("FINAL_GRADE_NOT_FOUND", "Final grade not found", 404)

        submission = db.scalar(
            select(Submission)
            .where(
                Submission.id == submission_id,
                Submission.assignment_id == assignment_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if submission is None:
            _fail("SUBMISSION_NOT_FOUND", "Submission not found", 404)
        if submission.status != "SUBMITTED":
            _fail("SUBMISSION_STATUS_INELIGIBLE", "Only submitted work can receive a new grade release")

        if has_active_grading_work(db, assignment_id, submission_id):
            _fail("ACTIVE_GRADING_WORK", "Active grading work blocks release")

        reviews = _applicable_reviews(db, final_grade=final_grade)
        objective_run = None
        if final_grade.objective_run_id is not None:
            objective_run = db.scalar(
                select(ObjectiveGradingRun)
                .where(
                    ObjectiveGradingRun.id == final_grade.objective_run_id,
                    ObjectiveGradingRun.assignment_id == assignment_id,
                    ObjectiveGradingRun.submission_id == submission_id,
                    ObjectiveGradingRun.status == RunStatus.COMPLETED,
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        llm_run = None
        if final_grade.llm_run_id is not None:
            llm_run = db.scalar(
                select(LLMGradingRun)
                .where(
                    LLMGradingRun.id == final_grade.llm_run_id,
                    LLMGradingRun.assignment_id == assignment_id,
                    LLMGradingRun.submission_id == submission_id,
                    LLMGradingRun.status == "COMPLETED",
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        try:
            feedback = build_student_safe_feedback(
                final_grade,
                objective_run=objective_run,
                llm_run=llm_run,
            )
        except StudentFeedbackError:
            _fail("FEEDBACK_EVIDENCE_INVALID", "Final-grade evidence cannot support safe feedback")

        audit = {
            "release_policy_version": RELEASE_POLICY_VERSION,
            "final_grade_id": str(final_grade.id),
            "submission_status": submission.status,
            "active_objective_work": False,
            "active_llm_work": False,
            "historical_final_grade_accepted": True,
            "applicable_reviews": reviews,
        }
        release = GradeRelease(
            id=uuid4(),
            final_grade_id=final_grade.id,
            assignment_id=assignment_id,
            submission_id=submission_id,
            released_by_id=current_actor.id,
            release_policy_version=RELEASE_POLICY_VERSION,
            feedback_policy_version=FEEDBACK_POLICY_VERSION,
            feedback_snapshot=_feedback_snapshot(feedback),
            request_fingerprint=fingerprint,
            eligibility_snapshot=audit,
        )
        db.add(release)
        submission.status = "GRADED"
        db.commit()
        db.refresh(release)
        return release
    except (GradeReleaseWorkflowError, GradingError):
        db.rollback()
        raise
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        _fail("GRADE_RELEASE_CONFLICT", "Release conflicted with another accepted request")
    except SQLAlchemyError:
        db.rollback()
        _fail("GRADE_RELEASE_STORAGE_UNAVAILABLE", "Grade-release storage is unavailable", 503)
