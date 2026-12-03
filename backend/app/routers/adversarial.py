from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.auth.authorization import require_assignment_staff
from app.database import get_db
from app.models.user import User
from app.reliability.adversarial import create_case, review_case, summarize_adversarial, synthetic_examples
from app.schemas.adversarial import AdversarialCaseCreate, AdversarialReviewCreate


router = APIRouter(prefix="/assignments/{assignment_id}", tags=["Adversarial Evaluation"])


@router.get("/adversarial-examples")
def examples(assignment_id: UUID, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_assignment_staff(db, assignment_id, actor)
    return synthetic_examples()


@router.post("/experiments/{experiment_id}/adversarial-cases", status_code=201)
def add_case(assignment_id: UUID, experiment_id: UUID, data: AdversarialCaseCreate,
             actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return jsonable_encoder(create_case(db, assignment_id, experiment_id, data, actor=actor))


@router.post("/experiments/{experiment_id}/adversarial-cases/{case_id}/review")
def review(assignment_id: UUID, experiment_id: UUID, case_id: UUID, data: AdversarialReviewCreate,
           actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return jsonable_encoder(review_case(db, assignment_id, experiment_id, case_id, data, actor=actor))


@router.get("/experiments/{experiment_id}/adversarial-cases")
def list_cases(assignment_id: UUID, experiment_id: UUID,
               actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services.experiment_service import get_experiment
    experiment = get_experiment(db, assignment_id, experiment_id, actor=actor)
    return jsonable_encoder(summarize_adversarial(db, experiment))
