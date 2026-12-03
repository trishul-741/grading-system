from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.database import get_db
from app.models.user import User
from app.schemas.grade_aggregation import (
    GradeAggregationApprovalCreate,
    GradeAggregationApprovalResponse,
)
from app.services.grade_aggregation_service import (
    approve_grade_aggregation_configuration,
    list_grade_aggregation_approvals,
)


router = APIRouter(
    prefix="/assignments/{assignment_id}/grade-aggregation-approvals",
    tags=["Grade Aggregation"],
)


@router.get(
    "/",
    response_model=list[GradeAggregationApprovalResponse],
)
def list_approvals(
    assignment_id: UUID,
    response: Response,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
):
    response.headers["Cache-Control"] = "no-store"
    return list_grade_aggregation_approvals(db, assignment_id, actor=actor)


@router.post(
    "/",
    response_model=GradeAggregationApprovalResponse,
    status_code=status.HTTP_201_CREATED,
)
def approve(
    assignment_id: UUID,
    data: GradeAggregationApprovalCreate,
    response: Response,
    db: Session = Depends(get_db),
    actor: User = Depends(get_current_user),
):
    response.headers["Cache-Control"] = "no-store"
    return approve_grade_aggregation_configuration(
        db,
        assignment_id,
        data,
        actor=actor,
    )
