"""Assignment staff only; analysis is read-only and invokes no model."""

from uuid import UUID

from fastapi import APIRouter, Depends, Response
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.database import get_db
from app.models.user import User
from app.reliability.analysis import analyze_experiment
from app.reliability.report import render_report


router = APIRouter(prefix="/assignments/{assignment_id}/experiments/{experiment_id}", tags=["Reliability Analysis"])


@router.get("/analysis")
def read_analysis(assignment_id: UUID, experiment_id: UUID, response: Response,
                  actor: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return analyze_experiment(db, assignment_id, experiment_id, actor=actor)


@router.get("/report", response_class=HTMLResponse)
def read_report(assignment_id: UUID, experiment_id: UUID,
                actor: User = Depends(get_current_user), db: Session = Depends(get_db)) -> HTMLResponse:
    return HTMLResponse(render_report(analyze_experiment(db, assignment_id, experiment_id, actor=actor)), headers={
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
    })
