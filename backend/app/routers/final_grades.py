from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.database import get_db
from app.models.user import User
from app.schemas.final_grade import (
    FinalGradeFinalizeRequest,
    FinalGradeResponse,
    GradeReleaseRequest,
    GradeReleaseResponse,
)
from app.services.final_grade_service import (
    finalize_persisted_grade,
    get_finalized_grade,
)
from app.services.grade_release_service import release_persisted_grade


router = APIRouter(
    prefix="/assignments/{assignment_id}/submissions/{submission_id}/final-grade",
    tags=["Final Grades"],
)


@router.post("/", response_model=FinalGradeResponse)
def finalize_grade(
    assignment_id: UUID,
    submission_id: UUID,
    data: FinalGradeFinalizeRequest,
    response: Response,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> FinalGradeResponse:
    response.headers["Cache-Control"] = "no-store"
    grade = finalize_persisted_grade(
        db,
        assignment_id,
        submission_id,
        objective_run_id=data.objective_run_id,
        llm_run_id=data.llm_run_id,
        actor=actor,
    )
    return FinalGradeResponse.model_validate(grade)


@router.get("/", response_model=FinalGradeResponse)
def read_final_grade(
    assignment_id: UUID,
    submission_id: UUID,
    response: Response,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> FinalGradeResponse:
    response.headers["Cache-Control"] = "no-store"
    return FinalGradeResponse.model_validate(
        get_finalized_grade(
            db,
            assignment_id,
            submission_id,
            actor=actor,
        )
    )


@router.post("/release", response_model=GradeReleaseResponse)
def release_grade(
    assignment_id: UUID,
    submission_id: UUID,
    data: GradeReleaseRequest,
    response: Response,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
) -> GradeReleaseResponse:
    response.headers["Cache-Control"] = "no-store"
    return GradeReleaseResponse.model_validate(
        release_persisted_grade(
            db,
            assignment_id,
            submission_id,
            data.final_grade_id,
            actor=actor,
        )
    )
