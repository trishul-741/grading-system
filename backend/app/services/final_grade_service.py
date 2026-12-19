"""Authorized, transactional persistence of Phase 12C final grades."""

import hashlib
import json
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth.authorization import authenticated_actor, require_assignment_manage
from app.grading.errors import GradingError
from app.models.assignment import Assignment
from app.models.final_grade import FinalGrade
from app.models.user import User
from app.reliability.evidence import EvidenceSource
from app.services.grade_aggregation_service import (
    GradeAggregationWorkflowError,
    PersistedGradeCandidate,
    _assess_persisted_grade_candidate,
)
from app.services.grading_configuration import lock_assignment_configuration
from app.services.grading_work import has_active_grading_work


class FinalGradeWorkflowError(GradingError):
    """Sanitized finalization error with a stable machine-readable code."""

    def __init__(self, status_code: int, reason_code: str, detail: str) -> None:
        super().__init__(status_code, detail)
        self.reason_code = reason_code


def _fail(reason_code: str, detail: str, status_code: int = 409) -> None:
    raise FinalGradeWorkflowError(status_code, reason_code, detail)


def _request_fingerprint(
    assignment_id: UUID,
    submission_id: UUID,
    objective_run_id: UUID | None,
    llm_run_id: UUID | None,
) -> str:
    payload = {
        "assignment_id": str(assignment_id),
        "submission_id": str(submission_id),
        "objective_run_id": str(objective_run_id) if objective_run_id else None,
        "llm_run_id": str(llm_run_id) if llm_run_id else None,
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def preview_persisted_grade(
    db: Session, assignment_id: UUID, submission_id: UUID, *,
    objective_run_id: UUID | None, llm_run_id: UUID | None, actor: User,
) -> PersistedGradeCandidate:
    """Validate finalization requirements and return a read-only grade proposal."""
    if db.new or db.dirty or db.deleted:
        _fail("SESSION_NOT_CLEAN", "Grade preview requires a session with no pending changes")
    try:
        require_assignment_manage(db, assignment_id, actor)
        assessment = _assess_persisted_grade_candidate(
            db, assignment_id, submission_id, objective_run_id=objective_run_id,
            llm_run_id=llm_run_id, actor=actor, require_submitted=True,
        )
        if has_active_grading_work(db, assignment_id, submission_id):
            _fail("ACTIVE_GRADING_WORK", "Active grading work blocks grade approval")
        return assessment.candidate
    except SQLAlchemyError:
        _fail("FINAL_GRADE_STORAGE_UNAVAILABLE", "Grade preview storage is unavailable", 503)
    finally:
        db.rollback()


def finalize_persisted_grade(
    db: Session,
    assignment_id: UUID,
    submission_id: UUID,
    *,
    objective_run_id: UUID | None,
    llm_run_id: UUID | None,
    actor: User,
) -> FinalGrade:
    """Revalidate explicit evidence and atomically persist one immutable final."""
    if (
        not isinstance(assignment_id, UUID)
        or not isinstance(submission_id, UUID)
        or (objective_run_id is not None and not isinstance(objective_run_id, UUID))
        or (llm_run_id is not None and not isinstance(llm_run_id, UUID))
    ):
        _fail("RUN_SELECTION_INVALID", "Assignment, submission, and selected run IDs must be UUIDs", 422)
    if db.new or db.dirty or db.deleted:
        _fail("SESSION_NOT_CLEAN", "Finalization requires a session with no pending changes")

    fingerprint = _request_fingerprint(
        assignment_id,
        submission_id,
        objective_run_id,
        llm_run_id,
    )
    try:
        require_assignment_manage(db, assignment_id, actor)
        current_actor = authenticated_actor(db, actor)
        lock_assignment_configuration(db, assignment_id)

        existing = db.scalar(
            select(FinalGrade)
            .where(
                FinalGrade.assignment_id == assignment_id,
                FinalGrade.submission_id == submission_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                _fail(
                    "FINAL_GRADE_CONFLICT",
                    "A different final grade already exists for this submission",
                )
            db.commit()
            db.refresh(existing)
            return existing

        assessment = _assess_persisted_grade_candidate(
            db,
            assignment_id,
            submission_id,
            objective_run_id=objective_run_id,
            llm_run_id=llm_run_id,
            actor=current_actor,
            require_submitted=True,
        )
        if has_active_grading_work(db, assignment_id, submission_id):
            _fail("ACTIVE_GRADING_WORK", "Active grading work blocks finalization")
        candidate = assessment.candidate
        selected_runs = dict(candidate.selected_run_ids)
        grade = FinalGrade(
            id=uuid4(),
            assignment_id=assignment_id,
            submission_id=submission_id,
            final_percentage=candidate.candidate.percentage,
            objective_run_id=selected_runs.get(EvidenceSource.OBJECTIVE),
            llm_run_id=selected_runs.get(EvidenceSource.LLM),
            approval_id=candidate.approval_id,
            configuration_version=candidate.configuration_version,
            configuration_sha256=assessment.configuration_sha256,
            aggregation_policy_version=candidate.candidate.policy_version,
            evidence_contract_version=assessment.evidence_snapshot["contract_version"],
            component_breakdown=list(assessment.component_breakdown),
            evidence_snapshot=assessment.evidence_snapshot,
            human_review_snapshot=assessment.human_review_snapshot,
            request_fingerprint=fingerprint,
            finalized_by_id=current_actor.id,
        )
        db.add(grade)
        db.commit()
        db.refresh(grade)
        return grade
    except (GradeAggregationWorkflowError, FinalGradeWorkflowError):
        db.rollback()
        raise
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        _fail("FINAL_GRADE_CONFLICT", "Finalization conflicted with another accepted grade")
    except SQLAlchemyError:
        db.rollback()
        _fail("FINAL_GRADE_STORAGE_UNAVAILABLE", "Final-grade storage is unavailable", 503)
    except (ArithmeticError, AttributeError, KeyError, TypeError, ValueError):
        db.rollback()
        _fail("FINAL_GRADE_INPUT_INVALID", "Persisted grading inputs are malformed or stale")


def get_finalized_grade(
    db: Session,
    assignment_id: UUID,
    submission_id: UUID,
    *,
    actor: User,
) -> FinalGrade:
    """Retrieve a finalized grade within the existing assignment-manager scope."""
    if not isinstance(assignment_id, UUID) or not isinstance(submission_id, UUID):
        raise HTTPException(422, "Assignment and submission identifiers must be UUIDs")
    try:
        require_assignment_manage(db, assignment_id, actor)
        grade = db.scalar(
            select(FinalGrade).where(
                FinalGrade.assignment_id == assignment_id,
                FinalGrade.submission_id == submission_id,
            )
        )
        if grade is None:
            raise HTTPException(404, "Final grade not found")
        return grade
    except HTTPException:
        raise
    except SQLAlchemyError:
        db.rollback()
        _fail("FINAL_GRADE_STORAGE_UNAVAILABLE", "Final-grade storage is unavailable", 503)
