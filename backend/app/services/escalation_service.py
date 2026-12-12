"""Assignment-scoped persistence for fresh human-escalation candidates."""

import hashlib
import json
from collections.abc import Sequence
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth.authorization import authenticated_actor, require_assignment_staff
from app.grading.errors import GradingError
from app.models.assignment import Assignment
from app.models.escalation import EscalationAuditEvent, EscalationCase
from app.models.submission import Submission
from app.models.user import User
from app.reliability.evidence import (
    DECISION_CONTRACT_VERSION,
    DecisionOutcome,
    EvidenceSource,
)
from app.reliability.evidence_integration import assess_persisted_evidence
from app.reliability.escalation import (
    ESCALATION_CONTRACT_VERSION,
    EscalationAction,
    recommend_escalation,
)
from app.services.grading_configuration import lock_assignment_configuration


def _request_declarations(
    required_sources: Sequence[EvidenceSource | str],
    required_criteria: Sequence[UUID | str],
) -> tuple[tuple[EvidenceSource, ...], tuple[UUID, ...]]:
    if not isinstance(required_sources, (tuple, list)) or not required_sources:
        raise GradingError(422, "required_sources must explicitly declare OBJECTIVE and/or LLM")
    try:
        sources = tuple(
            item if isinstance(item, EvidenceSource) else EvidenceSource(item)
            for item in required_sources
        )
    except (TypeError, ValueError):
        raise GradingError(422, "required_sources contains an unsupported evidence source") from None
    if len(set(sources)) != len(sources):
        raise GradingError(422, "required_sources must not contain duplicates")

    if not isinstance(required_criteria, (tuple, list)):
        raise GradingError(422, "required_criteria must be a sequence of criterion identifiers")
    try:
        criteria = tuple(
            item if isinstance(item, UUID) else UUID(item)
            for item in required_criteria
        )
    except (TypeError, ValueError, AttributeError):
        raise GradingError(422, "required_criteria contains an invalid identifier") from None
    if len(set(criteria)) != len(criteria):
        raise GradingError(422, "required_criteria must not contain duplicates")
    if EvidenceSource.LLM not in sources and criteria:
        raise GradingError(422, "required_criteria requires LLM as a declared source")
    return sources, criteria


def _authorized_staff(
    db: Session,
    assignment_id: UUID,
    actor: User,
) -> tuple[Assignment, User]:
    try:
        assignment = require_assignment_staff(db, assignment_id, actor)
        current_actor = authenticated_actor(db, actor)
        return assignment, current_actor
    except HTTPException as exc:
        raise GradingError(exc.status_code, str(exc.detail)) from None


def _canonical_context(
    *,
    assignment_id: UUID,
    submission_id: UUID,
    required_sources: tuple[EvidenceSource, ...],
    required_criteria: tuple[UUID, ...],
    selected_run_ids: tuple[tuple[EvidenceSource, UUID | None], ...],
    evidence_outcome: DecisionOutcome,
    recommendation: EscalationAction,
    reason_codes: tuple[str, ...],
) -> tuple[str, dict]:
    selected_by_source = dict(selected_run_ids)
    selected = {
        source.value: (
            str(selected_by_source[source])
            if selected_by_source.get(source) is not None
            else None
        )
        for source in EvidenceSource
    }
    context = {
        "assignment_id": str(assignment_id),
        "submission_id": str(submission_id),
        "required_sources": sorted(source.value for source in required_sources),
        "required_criteria": sorted(str(item) for item in required_criteria),
        "selected_run_ids": selected,
        "evidence_outcome": evidence_outcome.value,
        "recommendation": recommendation.value,
        "reason_codes": list(reason_codes),
        "evidence_contract_version": DECISION_CONTRACT_VERSION,
        "recommendation_contract_version": ESCALATION_CONTRACT_VERSION,
    }
    encoded = json.dumps(context, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(encoded.encode("ascii")).hexdigest(), context


def _matching_existing_case(
    db: Session,
    *,
    key: str,
    assignment_id: UUID,
    submission_id: UUID,
    context: dict,
) -> EscalationCase | None:
    case = db.scalar(select(EscalationCase).where(
        EscalationCase.idempotency_key == key,
        EscalationCase.assignment_id == assignment_id,
        EscalationCase.submission_id == submission_id,
    ))
    if case is None:
        return None
    selected = {
        "OBJECTIVE": str(case.selected_objective_run_id) if case.selected_objective_run_id else None,
        "LLM": str(case.selected_llm_run_id) if case.selected_llm_run_id else None,
    }
    if (
        case.required_sources != context["required_sources"]
        or case.required_criteria != context["required_criteria"]
        or selected != context["selected_run_ids"]
        or case.evidence_outcome != context["evidence_outcome"]
        or case.recommendation != context["recommendation"]
        or case.reason_codes != context["reason_codes"]
        or case.evidence_contract_version != context["evidence_contract_version"]
        or case.recommendation_contract_version != context["recommendation_contract_version"]
    ):
        raise GradingError(409, "Escalation idempotency context conflicts with an existing case")
    return case


def create_escalation_case(
    db: Session,
    assignment_id: UUID,
    submission_id: UUID,
    *,
    required_sources: Sequence[EvidenceSource | str],
    required_criteria: Sequence[UUID | str],
    objective_run_id: UUID | None = None,
    llm_run_id: UUID | None = None,
    actor: User,
) -> EscalationCase:
    """Reassess selected persisted runs and atomically create an eligible case.

    Recommendations and freshness attestations are deliberately not accepted as
    inputs. Phase 10B and Phase 11A run inside this trusted service.
    """
    sources, criteria = _request_declarations(required_sources, required_criteria)
    if not isinstance(assignment_id, UUID) or not isinstance(submission_id, UUID):
        raise GradingError(422, "Assignment and submission identifiers must be UUIDs")
    if objective_run_id is not None and not isinstance(objective_run_id, UUID):
        raise GradingError(422, "objective_run_id must be a UUID")
    if llm_run_id is not None and not isinstance(llm_run_id, UUID):
        raise GradingError(422, "llm_run_id must be a UUID")
    if db.new or db.dirty or db.deleted:
        raise GradingError(409, "Escalation assessment requires a session with no pending changes")

    key = None
    context = None
    try:
        _, current_actor = _authorized_staff(db, assignment_id, actor)
        lock_assignment_configuration(db, assignment_id)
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
            raise GradingError(404, "Submission not found")

        assessment = assess_persisted_evidence(
            db,
            submission_id=submission_id,
            required_sources=sources,
            required_criteria=criteria,
            objective_run_id=objective_run_id,
            llm_run_id=llm_run_id,
        )
        recommendation = recommend_escalation(
            assessment,
            assessment_is_current=True,
        )
        if recommendation.action != EscalationAction.HUMAN_REVIEW_CANDIDATE:
            raise GradingError(409, "Current assessment is not eligible for a human-review case")

        key, context = _canonical_context(
            assignment_id=assignment_id,
            submission_id=submission_id,
            required_sources=sources,
            required_criteria=criteria,
            selected_run_ids=recommendation.selected_run_ids,
            evidence_outcome=recommendation.evidence_outcome,
            recommendation=recommendation.action,
            reason_codes=recommendation.reason_codes,
        )
        existing = _matching_existing_case(
            db,
            key=key,
            assignment_id=assignment_id,
            submission_id=submission_id,
            context=context,
        )
        if existing is not None:
            db.rollback()
            return existing

        selected = dict(recommendation.selected_run_ids)
        case = EscalationCase(
            id=uuid4(),
            assignment_id=assignment_id,
            submission_id=submission_id,
            selected_objective_run_id=selected.get(EvidenceSource.OBJECTIVE),
            selected_llm_run_id=selected.get(EvidenceSource.LLM),
            required_sources=context["required_sources"],
            required_criteria=context["required_criteria"],
            evidence_outcome=recommendation.evidence_outcome.value,
            recommendation=recommendation.action.value,
            reason_codes=list(recommendation.reason_codes),
            evidence_contract_version=DECISION_CONTRACT_VERSION,
            recommendation_contract_version=ESCALATION_CONTRACT_VERSION,
            idempotency_key=key,
            status="OPEN",
            created_by=current_actor.id,
        )
        db.add(case)
        db.flush()
        db.add(EscalationAuditEvent(
            escalation_case_id=case.id,
            event_type="CASE_CREATED",
            actor_id=current_actor.id,
        ))
        db.commit()
        db.refresh(case)
        return case
    except GradingError:
        db.rollback()
        raise
    except ValueError:
        db.rollback()
        raise GradingError(409, "Selected grading evidence is malformed, stale, or incompatible") from None
    except IntegrityError:
        db.rollback()
        if key is None or context is None:
            raise GradingError(409, "Escalation case conflicted with another write") from None
        try:
            existing = _matching_existing_case(
                db,
                key=key,
                assignment_id=assignment_id,
                submission_id=submission_id,
                context=context,
            )
        except GradingError:
            db.rollback()
            raise
        except SQLAlchemyError:
            db.rollback()
            raise GradingError(503, "Escalation case storage is unavailable") from None
        if existing is not None:
            return existing
        raise GradingError(409, "Escalation case conflicted with another write") from None
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Escalation case storage is unavailable") from None


def get_escalation_case(
    db: Session,
    assignment_id: UUID,
    case_id: UUID,
    *,
    actor: User,
) -> EscalationCase:
    try:
        _authorized_staff(db, assignment_id, actor)
        case = db.scalar(select(EscalationCase).where(
            EscalationCase.id == case_id,
            EscalationCase.assignment_id == assignment_id,
        ))
        if case is None:
            raise GradingError(404, "Escalation case not found")
        return case
    except GradingError:
        raise
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Escalation case storage is unavailable") from None


def list_escalation_cases(
    db: Session,
    assignment_id: UUID,
    *,
    actor: User,
) -> list[EscalationCase]:
    try:
        _authorized_staff(db, assignment_id, actor)
        return list(db.scalars(
            select(EscalationCase)
            .where(EscalationCase.assignment_id == assignment_id)
            .order_by(EscalationCase.created_at, EscalationCase.id)
        ))
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Escalation case storage is unavailable") from None


def get_escalation_audit_history(
    db: Session,
    assignment_id: UUID,
    case_id: UUID,
    *,
    actor: User,
) -> list[EscalationAuditEvent]:
    get_escalation_case(db, assignment_id, case_id, actor=actor)
    try:
        return list(db.scalars(
            select(EscalationAuditEvent)
            .where(EscalationAuditEvent.escalation_case_id == case_id)
            .order_by(EscalationAuditEvent.created_at, EscalationAuditEvent.id)
        ))
    except SQLAlchemyError:
        db.rollback()
        raise GradingError(503, "Escalation audit history is unavailable") from None
