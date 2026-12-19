"""Authorized, append-only workflow for live escalation-case reviews."""

from collections import defaultdict
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth.authorization import (
    authenticated_actor,
    require_assignment_manage,
    require_assignment_staff,
)
from app.enums import TestStatus, UserRole
from app.grading.errors import GradingError
from app.models.assignment import Assignment
from app.models.escalation import EscalationAuditEvent, EscalationCase
from app.models.escalation_review import (
    EscalationReviewEvent,
    EscalationReviewSubmission,
)
from app.models.llm_grading import LLMCriterionResult, LLMGradingRun
from app.models.objective_grading import ObjectiveGradingRun, ObjectiveTestResult
from app.models.rubric import Rubric
from app.models.submission import Submission
from app.models.test_case import TestCase
from app.models.user import User
from app.reliability.evidence import DecisionOutcome, EvidenceSource
from app.reliability.evidence_integration import assess_persisted_evidence
from app.reliability.escalation import (
    ESCALATION_CONTRACT_VERSION,
    EscalationAction,
    recommend_escalation,
)
from app.reliability.human_review import (
    REVIEW_DECISION_CONTRACT_VERSION,
    HumanReviewOutcome,
    ReviewEventType,
    ReviewState,
    ReviewWorkflowSnapshot,
    derive_review_state,
)
from app.services.grading_configuration import lock_assignment_configuration


_REVIEWER_ROLES = {UserRole.INSTRUCTOR, UserRole.ADMIN}


def _authorized_actor(
    db: Session,
    assignment_id: UUID,
    actor: User,
    *,
    manage: bool,
) -> tuple[Assignment, User]:
    try:
        assignment = (
            require_assignment_manage(db, assignment_id, actor)
            if manage
            else require_assignment_staff(db, assignment_id, actor)
        )
        return assignment, authenticated_actor(db, actor)
    except HTTPException as exc:
        raise GradingError(exc.status_code, str(exc.detail)) from None


def _events_for_case(db: Session, case_id: UUID, *, lock: bool = False) -> list[EscalationReviewEvent]:
    query = (
        select(EscalationReviewEvent)
        .where(EscalationReviewEvent.case_id == case_id)
        .order_by(EscalationReviewEvent.sequence)
        .execution_options(autoflush=False, populate_existing=True)
    )
    if lock:
        query = query.with_for_update()
    return list(db.scalars(query))


def _derive(events: list[EscalationReviewEvent]) -> ReviewWorkflowSnapshot:
    try:
        return derive_review_state(events)
    except (AttributeError, TypeError, ValueError):
        raise GradingError(409, "Escalation review history is malformed") from None


def _lock_freshness_inputs(db: Session, case: EscalationCase) -> None:
    """Lock existing evidence/configuration rows through the transition commit."""
    submission_id = db.scalar(
        select(Submission.id)
        .where(
            Submission.id == case.submission_id,
            Submission.assignment_id == case.assignment_id,
        )
        .with_for_update()
    )
    if submission_id is None:
        raise GradingError(409, "The grading evidence for this case is stale or incompatible")

    list(db.scalars(
        select(Rubric.id)
        .where(Rubric.assignment_id == case.assignment_id)
        .with_for_update()
    ))
    list(db.scalars(
        select(TestCase.id)
        .where(
            TestCase.assignment_id == case.assignment_id,
            TestCase.status == TestStatus.APPROVED,
        )
        .with_for_update()
    ))

    selected_runs = (
        (
            case.selected_objective_run_id,
            ObjectiveGradingRun,
            ObjectiveTestResult,
            ObjectiveTestResult.grading_run_id,
        ),
        (
            case.selected_llm_run_id,
            LLMGradingRun,
            LLMCriterionResult,
            LLMCriterionResult.run_id,
        ),
    )
    for run_id, run_model, result_model, result_run_column in selected_runs:
        if run_id is None:
            continue
        db.scalar(select(run_model.id).where(run_model.id == run_id).with_for_update())
        list(db.scalars(
            select(result_model.id)
            .where(result_run_column == run_id)
            .with_for_update()
        ))


def _fresh_assessment(db: Session, case: EscalationCase) -> None:
    try:
        sources = tuple(EvidenceSource(value) for value in case.required_sources)
        criteria = tuple(UUID(value) for value in case.required_criteria)
        assessment = assess_persisted_evidence(
            db,
            submission_id=case.submission_id,
            required_sources=sources,
            required_criteria=criteria,
            objective_run_id=case.selected_objective_run_id,
            llm_run_id=case.selected_llm_run_id,
        )
        recommendation = recommend_escalation(
            assessment,
            assessment_is_current=True,
        )
        selected = dict(recommendation.selected_run_ids)
        matches = (
            recommendation.action == EscalationAction.HUMAN_REVIEW_CANDIDATE
            and recommendation.evidence_outcome == DecisionOutcome(case.evidence_outcome)
            and recommendation.reason_codes == tuple(case.reason_codes)
            and selected.get(EvidenceSource.OBJECTIVE) == case.selected_objective_run_id
            and selected.get(EvidenceSource.LLM) == case.selected_llm_run_id
            and case.evidence_contract_version == assessment.decision.contract_version
            and case.recommendation_contract_version == ESCALATION_CONTRACT_VERSION
        )
        if not matches:
            raise ValueError("assessment differs from the immutable escalation context")
    except (AttributeError, TypeError, ValueError):
        raise GradingError(409, "The grading evidence for this case is stale or incompatible") from None


def _transition_context(
    db: Session,
    assignment_id: UUID,
    case_id: UUID,
    actor: User,
) -> tuple[EscalationCase, User, list[EscalationReviewEvent], ReviewWorkflowSnapshot]:
    if db.new or db.dirty or db.deleted:
        raise GradingError(409, "Review transition requires a session with no pending changes")
    _authorized_actor(db, assignment_id, actor, manage=True)
    lock_assignment_configuration(db, assignment_id)
    case = db.scalar(
        select(EscalationCase)
        .where(
            EscalationCase.id == case_id,
            EscalationCase.assignment_id == assignment_id,
        )
        .with_for_update()
        .execution_options(autoflush=False, populate_existing=True)
    )
    if case is None:
        raise GradingError(404, "Escalation case not found")
    events = _events_for_case(db, case.id, lock=True)
    snapshot = _derive(events)
    _lock_freshness_inputs(db, case)
    _fresh_assessment(db, case)
    return case, authenticated_actor(db, actor), events, snapshot


def _require_state(snapshot: ReviewWorkflowSnapshot, expected: ReviewState) -> None:
    if snapshot.state != expected:
        raise GradingError(409, f"Review action requires the case to be {expected.value}")


def _append_event(
    db: Session,
    *,
    case: EscalationCase,
    events: list[EscalationReviewEvent],
    event_type: ReviewEventType,
    actor_id: UUID,
    reviewer_id: UUID,
    review_submission_id: UUID | None = None,
) -> None:
    db.add(EscalationReviewEvent(
        id=uuid4(),
        case_id=case.id,
        sequence=len(events) + 1,
        event_type=event_type.value,
        actor_id=actor_id,
        reviewer_id=reviewer_id,
        review_submission_id=review_submission_id,
    ))


def _commit_transition(db: Session, operation: str) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise GradingError(409, f"{operation} conflicted with another workflow change") from None
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Live review storage is unavailable") from None


def _check_reviewer(db: Session, assignment_id: UUID, reviewer_id: UUID) -> User:
    reviewer = db.get(User, reviewer_id, populate_existing=True)
    if (
        reviewer is None
        or not reviewer.is_active
        or reviewer.role not in _REVIEWER_ROLES
    ):
        raise GradingError(403, "Reviewer must be an active instructor or administrator")
    _authorized_actor(db, assignment_id, reviewer, manage=True)
    return reviewer


def assign_escalation_reviewer(
    db: Session,
    assignment_id: UUID,
    case_id: UUID,
    reviewer_id: UUID,
    *,
    actor: User,
) -> dict:
    if not isinstance(reviewer_id, UUID):
        raise GradingError(422, "reviewer_id must be a UUID")
    try:
        case, current_actor, events, snapshot = _transition_context(
            db, assignment_id, case_id, actor,
        )
        _require_state(snapshot, ReviewState.OPEN)
        reviewer = _check_reviewer(db, assignment_id, reviewer_id)
        _append_event(
            db,
            case=case,
            events=events,
            event_type=ReviewEventType.ASSIGNED,
            actor_id=current_actor.id,
            reviewer_id=reviewer.id,
        )
        _commit_transition(db, "Reviewer assignment")
    except GradingError:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Live review storage is unavailable") from None
    return get_escalation_review_detail(db, assignment_id, case_id, actor=current_actor)


def start_escalation_review(
    db: Session,
    assignment_id: UUID,
    case_id: UUID,
    *,
    actor: User,
) -> dict:
    try:
        case, current_actor, events, snapshot = _transition_context(
            db, assignment_id, case_id, actor,
        )
        _require_state(snapshot, ReviewState.ASSIGNED)
        if snapshot.reviewer_id != current_actor.id:
            raise GradingError(403, "Only the assigned reviewer may start this review")
        _append_event(
            db,
            case=case,
            events=events,
            event_type=ReviewEventType.IN_REVIEW,
            actor_id=current_actor.id,
            reviewer_id=current_actor.id,
        )
        _commit_transition(db, "Review start")
    except GradingError:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Live review storage is unavailable") from None
    return get_escalation_review_detail(db, assignment_id, case_id, actor=current_actor)


def submit_escalation_review(
    db: Session,
    assignment_id: UUID,
    case_id: UUID,
    *,
    outcome: HumanReviewOutcome | str,
    rationale: str,
    actor: User,
) -> dict:
    if not isinstance(outcome, HumanReviewOutcome):
        try:
            outcome = HumanReviewOutcome(outcome)
        except (TypeError, ValueError):
            raise GradingError(422, "Review outcome is unsupported") from None
    if not isinstance(rationale, str) or "\x00" in rationale:
        raise GradingError(422, "Review rationale must be valid nonempty text")
    try:
        rationale.encode("utf-8")
    except UnicodeError:
        raise GradingError(422, "Review rationale must be valid UTF-8") from None
    rationale = rationale.strip()
    if not rationale or len(rationale) > 4000:
        raise GradingError(422, "Review rationale must contain 1 to 4000 characters")

    try:
        case, current_actor, events, snapshot = _transition_context(
            db, assignment_id, case_id, actor,
        )
        _require_state(snapshot, ReviewState.IN_REVIEW)
        if snapshot.reviewer_id != current_actor.id:
            raise GradingError(403, "Only the assigned reviewer may submit this review")
        record = EscalationReviewSubmission(
            id=uuid4(),
            case_id=case.id,
            reviewer_id=current_actor.id,
            selected_objective_run_id=case.selected_objective_run_id,
            selected_llm_run_id=case.selected_llm_run_id,
            criterion_ids=list(case.required_criteria),
            outcome=outcome.value,
            rationale=rationale,
            decision_contract_version=REVIEW_DECISION_CONTRACT_VERSION,
        )
        db.add(record)
        db.flush()
        _append_event(
            db,
            case=case,
            events=events,
            event_type=ReviewEventType.REVIEW_SUBMITTED,
            actor_id=current_actor.id,
            reviewer_id=current_actor.id,
            review_submission_id=record.id,
        )
        _commit_transition(db, "Review submission")
    except GradingError:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise GradingError(409, "Review submission conflicted with another workflow change") from None
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Live review storage is unavailable") from None
    return get_escalation_review_detail(db, assignment_id, case_id, actor=current_actor)


def _valid_review_record(
    db: Session,
    case: EscalationCase,
    snapshot: ReviewWorkflowSnapshot,
) -> EscalationReviewSubmission:
    record = db.scalar(
        select(EscalationReviewSubmission)
        .where(
            EscalationReviewSubmission.id == snapshot.review_submission_id,
            EscalationReviewSubmission.case_id == case.id,
        )
        .execution_options(autoflush=False, populate_existing=True)
    )
    return _validate_review_record(case, snapshot, record)


def _validate_review_record(
    case: EscalationCase,
    snapshot: ReviewWorkflowSnapshot,
    record: EscalationReviewSubmission | None,
) -> EscalationReviewSubmission:
    if snapshot.review_submission_id is None or snapshot.reviewer_id is None:
        raise GradingError(409, "A valid review submission is required before resolution")
    try:
        expected_criteria = tuple(UUID(value) for value in case.required_criteria)
        record_criteria = tuple(UUID(value) for value in record.criterion_ids) if record else ()
        valid = (
            record is not None
            and record.id == snapshot.review_submission_id
            and record.reviewer_id == snapshot.reviewer_id
            and record.selected_objective_run_id == case.selected_objective_run_id
            and record.selected_llm_run_id == case.selected_llm_run_id
            and record_criteria == expected_criteria
            and isinstance(HumanReviewOutcome(record.outcome), HumanReviewOutcome)
            and record.decision_contract_version == REVIEW_DECISION_CONTRACT_VERSION
            and isinstance(record.rationale, str)
            and 1 <= len(record.rationale.strip()) <= 4000
        )
    except (AttributeError, TypeError, ValueError):
        valid = False
    if record is None or not valid:
        raise GradingError(409, "Review submission is malformed or incompatible")
    return record


def _validate_record_state(
    case: EscalationCase,
    snapshot: ReviewWorkflowSnapshot,
    record: EscalationReviewSubmission | None,
) -> EscalationReviewSubmission | None:
    submitted = snapshot.state in {ReviewState.REVIEW_SUBMITTED, ReviewState.RESOLVED}
    if submitted:
        return _validate_review_record(case, snapshot, record)
    if record is not None or snapshot.review_submission_id is not None:
        raise GradingError(409, "Escalation review history is malformed")
    return None


def resolve_escalation_review(
    db: Session,
    assignment_id: UUID,
    case_id: UUID,
    *,
    actor: User,
) -> dict:
    try:
        case, current_actor, events, snapshot = _transition_context(
            db, assignment_id, case_id, actor,
        )
        _require_state(snapshot, ReviewState.REVIEW_SUBMITTED)
        _valid_review_record(db, case, snapshot)
        if snapshot.reviewer_id is None:
            raise GradingError(409, "Assigned reviewer identity is missing")
        _append_event(
            db,
            case=case,
            events=events,
            event_type=ReviewEventType.RESOLVED,
            actor_id=current_actor.id,
            reviewer_id=snapshot.reviewer_id,
        )
        _commit_transition(db, "Review resolution")
    except GradingError:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Live review storage is unavailable") from None
    return get_escalation_review_detail(db, assignment_id, case_id, actor=current_actor)


def _review_payload(record: EscalationReviewSubmission | None) -> dict | None:
    if record is None:
        return None
    return {
        "id": record.id,
        "case_id": record.case_id,
        "reviewer_id": record.reviewer_id,
        "selected_objective_run_id": record.selected_objective_run_id,
        "selected_llm_run_id": record.selected_llm_run_id,
        "criterion_ids": record.criterion_ids,
        "outcome": record.outcome,
        "rationale": record.rationale,
        "decision_contract_version": record.decision_contract_version,
        "created_at": record.created_at,
    }


def _case_payload(
    case: EscalationCase,
    snapshot: ReviewWorkflowSnapshot,
    record: EscalationReviewSubmission | None,
    *,
    detail: bool,
) -> dict:
    payload = {
        "id": case.id,
        "assignment_id": case.assignment_id,
        "submission_id": case.submission_id,
        "evidence_outcome": case.evidence_outcome,
        "recommendation": case.recommendation,
        "reason_codes": case.reason_codes,
        "status": case.status,
        "review_state": snapshot.state,
        "assigned_reviewer_id": snapshot.reviewer_id,
        "created_at": case.created_at,
    }
    if detail:
        payload.update({
            "selected_objective_run_id": case.selected_objective_run_id,
            "selected_llm_run_id": case.selected_llm_run_id,
            "required_sources": case.required_sources,
            "required_criteria": case.required_criteria,
            "evidence_contract_version": case.evidence_contract_version,
            "recommendation_contract_version": case.recommendation_contract_version,
            "created_by": case.created_by,
            "updated_at": case.updated_at,
            "review_submission": _review_payload(record),
        })
    return payload


def list_escalation_review_cases(
    db: Session,
    assignment_id: UUID,
    *,
    actor: User,
) -> list[dict]:
    try:
        _authorized_actor(db, assignment_id, actor, manage=False)
        cases = list(db.scalars(
            select(EscalationCase)
            .where(EscalationCase.assignment_id == assignment_id)
            .order_by(EscalationCase.created_at, EscalationCase.id)
        ))
        case_ids = [case.id for case in cases]
        events_by_case: dict[UUID, list[EscalationReviewEvent]] = defaultdict(list)
        records_by_case = {}
        if case_ids:
            for event_record in db.scalars(
                select(EscalationReviewEvent)
                .where(EscalationReviewEvent.case_id.in_(case_ids))
                .order_by(EscalationReviewEvent.case_id, EscalationReviewEvent.sequence)
            ):
                events_by_case[event_record.case_id].append(event_record)
            for record in db.scalars(
                select(EscalationReviewSubmission)
                .where(EscalationReviewSubmission.case_id.in_(case_ids))
            ):
                records_by_case[record.case_id] = record
        result = []
        for case in cases:
            snapshot = _derive(events_by_case[case.id])
            record = _validate_record_state(
                case, snapshot, records_by_case.get(case.id),
            )
            result.append(_case_payload(case, snapshot, record, detail=False))
        return result
    except GradingError:
        raise
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Escalation review storage is unavailable") from None


def _read_case(
    db: Session,
    assignment_id: UUID,
    case_id: UUID,
    actor: User,
) -> EscalationCase:
    _authorized_actor(db, assignment_id, actor, manage=False)
    case = db.scalar(
        select(EscalationCase).where(
            EscalationCase.id == case_id,
            EscalationCase.assignment_id == assignment_id,
        )
    )
    if case is None:
        raise GradingError(404, "Escalation case not found")
    return case


def get_escalation_review_detail(
    db: Session,
    assignment_id: UUID,
    case_id: UUID,
    *,
    actor: User,
) -> dict:
    try:
        case = _read_case(db, assignment_id, case_id, actor)
        events = _events_for_case(db, case.id)
        snapshot = _derive(events)
        record = db.scalar(
            select(EscalationReviewSubmission)
            .where(EscalationReviewSubmission.case_id == case.id)
            .execution_options(autoflush=False, populate_existing=True)
        )
        record = _validate_record_state(case, snapshot, record)
        return _case_payload(case, snapshot, record, detail=True)
    except GradingError:
        raise
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Escalation review storage is unavailable") from None


def get_escalation_review_audit(
    db: Session,
    assignment_id: UUID,
    case_id: UUID,
    *,
    actor: User,
) -> list[dict]:
    try:
        case = _read_case(db, assignment_id, case_id, actor)
        original = list(db.scalars(
            select(EscalationAuditEvent)
            .where(EscalationAuditEvent.escalation_case_id == case.id)
            .order_by(EscalationAuditEvent.created_at, EscalationAuditEvent.id)
        ))
        if (
            len(original) != 1
            or original[0].event_type != "CASE_CREATED"
            or original[0].actor_id != case.created_by
        ):
            raise GradingError(409, "Escalation case audit history is malformed")
        workflow_events = _events_for_case(db, case.id)
        snapshot = _derive(workflow_events)
        review_ids = [
            item.review_submission_id
            for item in workflow_events
            if item.review_submission_id is not None
        ]
        records = {}
        if review_ids:
            records = {
                item.id: item
                for item in db.scalars(
                    select(EscalationReviewSubmission)
                    .where(EscalationReviewSubmission.id.in_(review_ids))
                )
            }
        linked_record = (
            records.get(snapshot.review_submission_id)
            if snapshot.review_submission_id is not None
            else None
        )
        _validate_record_state(case, snapshot, linked_record)
        entries = [
            {
                "id": item.id,
                "sequence": 0,
                "event_type": item.event_type,
                "actor_id": item.actor_id,
                "reviewer_id": None,
                "review_submission_id": None,
                "outcome": None,
                "created_at": item.created_at,
            }
            for item in original
        ]
        entries.extend(
            {
                "id": item.id,
                "sequence": item.sequence,
                "event_type": item.event_type,
                "actor_id": item.actor_id,
                "reviewer_id": item.reviewer_id,
                "review_submission_id": item.review_submission_id,
                "outcome": (
                    records[item.review_submission_id].outcome
                    if item.review_submission_id in records
                    else None
                ),
                "created_at": item.created_at,
            }
            for item in workflow_events
        )
        return sorted(entries, key=lambda item: (item["created_at"], item["sequence"], str(item["id"])))
    except GradingError:
        raise
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Escalation review audit history is unavailable") from None
