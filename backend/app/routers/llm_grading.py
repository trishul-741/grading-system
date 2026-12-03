"""Asynchronous LLM grading queue and staff-only historical evidence."""

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.database import get_db
from app.llm_grading.config import LLMGradingSettings, get_llm_grading_settings
from app.models.user import User
from app.schemas.llm_grading import LLMGradingRequest, LLMGradingRunResponse
from app.services.llm_grading_service import (
    enqueue_llm_grading, get_latest_llm_grading_run, get_llm_grading_run,
)


router = APIRouter(prefix="/assignments/{assignment_id}/submissions/{submission_id}", tags=["LLM Grading"])


@router.post("/grade/llm", response_model=LLMGradingRunResponse, status_code=202)
def queue_llm_grading(
    assignment_id: UUID, submission_id: UUID,
    data: LLMGradingRequest = LLMGradingRequest(),
    actor: User = Depends(get_current_user),
    settings: LLMGradingSettings = Depends(get_llm_grading_settings),
    db: Session = Depends(get_db),
) -> LLMGradingRunResponse:
    return LLMGradingRunResponse.model_validate(enqueue_llm_grading(
        db, assignment_id, submission_id, actor=actor, settings=settings,
    ))


@router.get("/llm-grading-runs/latest", response_model=LLMGradingRunResponse)
def latest_llm_grading(
    assignment_id: UUID, submission_id: UUID,
    actor: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> LLMGradingRunResponse:
    return LLMGradingRunResponse.model_validate(get_latest_llm_grading_run(
        db, assignment_id, submission_id, actor=actor,
    ))


@router.get("/llm-grading-runs/{run_id}", response_model=LLMGradingRunResponse)
def read_llm_grading(
    assignment_id: UUID, submission_id: UUID, run_id: UUID,
    actor: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> LLMGradingRunResponse:
    return LLMGradingRunResponse.model_validate(get_llm_grading_run(
        db, assignment_id, submission_id, run_id, actor=actor,
    ))
