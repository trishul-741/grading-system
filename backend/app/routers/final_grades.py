from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.database import get_db
from app.models.user import User
from app.schemas.final_grade import (
    FinalGradeFinalizeRequest,
    FinalGradeResponse,
    FinalGradePreviewResponse,
    GradeReleaseRequest,
    GradeReleaseResponse,
)
from app.services.final_grade_service import (
    finalize_persisted_grade,
    get_finalized_grade,
    preview_persisted_grade,
)
from app.services.grade_release_service import get_grade_release, release_persisted_grade
from app.reliability.evidence import EvidenceSource


router = APIRouter(
    prefix="/assignments/{assignment_id}/submissions/{submission_id}/final-grade",
    tags=["Final Grades"],
)


@router.post("/preview", response_model=FinalGradePreviewResponse)
def preview_grade(
    assignment_id: UUID, submission_id: UUID, data: FinalGradeFinalizeRequest,
    response: Response, db: Session = Depends(get_db), actor: User = Depends(get_current_user),
) -> FinalGradePreviewResponse:
    response.headers["Cache-Control"] = "no-store"
    preview = preview_persisted_grade(
        db, assignment_id, submission_id, objective_run_id=data.objective_run_id,
        llm_run_id=data.llm_run_id, actor=actor,
    )
    selected = dict(preview.selected_run_ids)
    return FinalGradePreviewResponse(
        final_percentage=preview.candidate.percentage, configuration_version=preview.configuration_version,
        approval_id=preview.approval_id, objective_run_id=selected.get(EvidenceSource.OBJECTIVE),
        llm_run_id=selected.get(EvidenceSource.LLM),
        components=[{
            "source": component.source.value, "run_id": component.run_id,
            "rubric_weight": component.rubric_weight, "score_percentage": component.score_percentage,
            "weighted_contribution": component.weighted_contribution,
        } for component in preview.candidate.components],
        checks=["Rubric mapping approved", "Required engines completed", "Configuration and source verified",
                "Rubric evidence sufficient", "Human review requirements satisfied", "Grading queue clear"],
    )


@router.get("/release", response_model=GradeReleaseResponse)
def read_release(
    assignment_id: UUID, submission_id: UUID, response: Response,
    db: Session = Depends(get_db), actor: User = Depends(get_current_user),
) -> GradeReleaseResponse:
    response.headers["Cache-Control"] = "no-store"
    return GradeReleaseResponse.model_validate(get_grade_release(db, assignment_id, submission_id, actor=actor))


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
