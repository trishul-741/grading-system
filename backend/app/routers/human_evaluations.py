"""Private blind annotation context and independently versioned human marks."""

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.database import get_db
from app.models.user import User
from app.schemas.human_evaluation import AnnotationContext, HumanEvaluationCreate, HumanEvaluationResponse
from app.services.human_evaluation_service import (
    get_annotation_context, list_human_evaluations, record_human_evaluation,
)


router = APIRouter(prefix="/assignments/{assignment_id}/experiments/{experiment_id}/submissions/{submission_id}", tags=["Human Evaluations"])


@router.get("/annotation-context", response_model=AnnotationContext)
def annotation_context(assignment_id: UUID, experiment_id: UUID, submission_id: UUID,
                       actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return get_annotation_context(db, assignment_id, experiment_id, submission_id, actor=actor)


@router.post("/human-evaluations", response_model=HumanEvaluationResponse, status_code=201)
def annotate(assignment_id: UUID, experiment_id: UUID, submission_id: UUID, data: HumanEvaluationCreate,
             actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return HumanEvaluationResponse.model_validate(record_human_evaluation(
        db, assignment_id, experiment_id, submission_id, data, actor=actor,
    ))


@router.get("/human-evaluations", response_model=list[HumanEvaluationResponse])
def annotations(assignment_id: UUID, experiment_id: UUID, submission_id: UUID,
                actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [HumanEvaluationResponse.model_validate(item) for item in list_human_evaluations(
        db, assignment_id, experiment_id, submission_id, actor=actor,
    )]
