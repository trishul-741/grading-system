"""Checks for active grading work under the shared assignment lock."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.grading.enums import RunStatus
from app.models.llm_grading import LLMGradingRun
from app.models.objective_grading import ObjectiveGradingRun


def has_active_grading_work(db: Session, assignment_id: UUID, submission_id: UUID) -> bool:
    """Lock active objective and LLM rows in that order. Caller holds the assignment lock."""
    found_active_work = False
    for model, statuses in (
        (ObjectiveGradingRun, (RunStatus.QUEUED, RunStatus.RUNNING)),
        (LLMGradingRun, ("QUEUED", "RUNNING")),
    ):
        active_ids = db.scalars(
            select(model.id)
            .where(
                model.assignment_id == assignment_id,
                model.submission_id == submission_id,
                model.status.in_(statuses),
            )
            .order_by(model.id)
            .with_for_update()
        ).all()
        found_active_work = bool(active_ids) or found_active_work
    return found_active_work
