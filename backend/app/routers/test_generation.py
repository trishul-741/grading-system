from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.database import get_db
from app.models.user import User
from app.schemas.test_generation import TestGenerationRequest, TestGenerationResponse
from app.services.test_generation_service import enqueue_test_generation, list_test_generation_jobs


router = APIRouter(prefix="/assignments/{assignment_id}/test-generation", tags=["Test Generation"])


@router.post("/", response_model=TestGenerationResponse, status_code=status.HTTP_202_ACCEPTED)
def generate(assignment_id: UUID, data: TestGenerationRequest, response: Response,
             db: Session = Depends(get_db), actor: User = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    return enqueue_test_generation(db, assignment_id, data, actor=actor)


@router.get("/", response_model=list[TestGenerationResponse])
def history(assignment_id: UUID, response: Response, db: Session = Depends(get_db), actor: User = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    return list_test_generation_jobs(db, assignment_id, actor=actor)
