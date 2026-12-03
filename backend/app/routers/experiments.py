"""Private authenticated experiment configuration, orchestration, and results."""

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.database import get_db
from app.llm_grading.config import LLMGradingSettings, get_llm_grading_settings
from app.models.user import User
from app.schemas.experiment import ExperimentCreate, ExperimentResponse, ExperimentResultsResponse
from app.schemas.llm_grading import LLMGradingRunResponse
from app.services.experiment_service import (
    cancel_experiment, create_experiment, get_experiment, start_experiment,
)


router = APIRouter(prefix="/assignments/{assignment_id}/experiments", tags=["Reliability Experiments"])


@router.post("", response_model=ExperimentResponse, status_code=201)
def create(assignment_id: UUID, data: ExperimentCreate, actor: User = Depends(get_current_user),
           settings: LLMGradingSettings = Depends(get_llm_grading_settings), db: Session = Depends(get_db)):
    return ExperimentResponse.model_validate(create_experiment(db, assignment_id, data, actor=actor, settings=settings))


@router.get("/{experiment_id}", response_model=ExperimentResponse)
def read(assignment_id: UUID, experiment_id: UUID, actor: User = Depends(get_current_user),
         db: Session = Depends(get_db)):
    return ExperimentResponse.model_validate(get_experiment(db, assignment_id, experiment_id, actor=actor))


@router.post("/{experiment_id}/start", response_model=ExperimentResponse, status_code=202)
def start(assignment_id: UUID, experiment_id: UUID, actor: User = Depends(get_current_user),
          db: Session = Depends(get_db)):
    return ExperimentResponse.model_validate(start_experiment(db, assignment_id, experiment_id, actor=actor))


@router.post("/{experiment_id}/cancel", response_model=ExperimentResponse)
def cancel(assignment_id: UUID, experiment_id: UUID, actor: User = Depends(get_current_user),
           db: Session = Depends(get_db)):
    return ExperimentResponse.model_validate(cancel_experiment(db, assignment_id, experiment_id, actor=actor))


@router.get("/{experiment_id}/results", response_model=ExperimentResultsResponse)
def results(assignment_id: UUID, experiment_id: UUID, actor: User = Depends(get_current_user),
            db: Session = Depends(get_db)):
    experiment = get_experiment(db, assignment_id, experiment_id, actor=actor)
    runs = [LLMGradingRunResponse.model_validate(attempt.run) for entry in experiment.entries
            for attempt in entry.attempts if attempt.run is not None]
    return ExperimentResultsResponse(experiment=ExperimentResponse.model_validate(experiment), runs=runs)
