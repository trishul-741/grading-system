"""Staff API for the Phase 11C live escalation-review workflow."""

from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.database import get_db
from app.models.user import User
from app.schemas.escalation_review import (
    EscalationCaseDetail,
    EscalationCaseListItem,
    ReviewAuditEntry,
    ReviewerAssignmentRequest,
    ReviewSubmissionRequest,
)
from app.services.escalation_review_service import (
    assign_escalation_reviewer,
    get_escalation_review_audit,
    get_escalation_review_detail,
    list_escalation_review_cases,
    resolve_escalation_review,
    start_escalation_review,
    submit_escalation_review,
)


router = APIRouter(
    prefix="/assignments/{assignment_id}/escalation-cases",
    tags=["Escalation Reviews"],
)


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"


@router.get("", response_model=list[EscalationCaseListItem])
def list_cases(
    assignment_id: UUID,
    response: Response,
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _no_store(response)
    return list_escalation_review_cases(db, assignment_id, actor=actor)


@router.get("/{case_id}", response_model=EscalationCaseDetail)
def read_case(
    assignment_id: UUID,
    case_id: UUID,
    response: Response,
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _no_store(response)
    return get_escalation_review_detail(db, assignment_id, case_id, actor=actor)


@router.get("/{case_id}/audit", response_model=list[ReviewAuditEntry])
def audit_history(
    assignment_id: UUID,
    case_id: UUID,
    response: Response,
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _no_store(response)
    return get_escalation_review_audit(db, assignment_id, case_id, actor=actor)


@router.post("/{case_id}/assignment", response_model=EscalationCaseDetail)
def assign_reviewer(
    assignment_id: UUID,
    case_id: UUID,
    data: ReviewerAssignmentRequest,
    response: Response,
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _no_store(response)
    return assign_escalation_reviewer(
        db, assignment_id, case_id, data.reviewer_id, actor=actor,
    )


@router.post("/{case_id}/start", response_model=EscalationCaseDetail)
def start_review(
    assignment_id: UUID,
    case_id: UUID,
    response: Response,
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _no_store(response)
    return start_escalation_review(db, assignment_id, case_id, actor=actor)


@router.post("/{case_id}/review", response_model=EscalationCaseDetail)
def submit_review(
    assignment_id: UUID,
    case_id: UUID,
    data: ReviewSubmissionRequest,
    response: Response,
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _no_store(response)
    return submit_escalation_review(
        db,
        assignment_id,
        case_id,
        outcome=data.outcome,
        rationale=data.rationale,
        actor=actor,
    )


@router.post("/{case_id}/resolve", response_model=EscalationCaseDetail)
def resolve_review(
    assignment_id: UUID,
    case_id: UUID,
    response: Response,
    actor: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _no_store(response)
    return resolve_escalation_review(db, assignment_id, case_id, actor=actor)
