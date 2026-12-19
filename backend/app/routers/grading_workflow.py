"""Staff orchestration boundary; dispatches one engine using existing durable queues."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.authorization import require_assignment_staff
from app.auth.dependencies import get_current_user
from app.database import get_db
from app.grading.config import get_objective_grading_settings
from app.grading.errors import GradingError
from app.llm_grading.config import get_llm_grading_settings, validate_configuration
from app.models import Rubric, Submission, TestCase, User
from app.models.final_grade import FinalGrade
from app.models.grade_aggregation import GradeAggregationApproval
from app.models.llm_grading import LLMGradingRun
from app.models.objective_grading import ObjectiveGradingRun
from app.enums import TestStatus
from app.services.llm_grading_service import enqueue_llm_grading
from app.services.objective_grading_service import enqueue_objective_grading

router = APIRouter(prefix="/assignments/{assignment_id}/submissions/{submission_id}/grading-workflow", tags=["Grading Orchestrator"])


class DispatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    engine: Literal["OBJECTIVE", "LLM"]


def value(item):
    return getattr(item, "value", item)


def workflow(db, assignment_id, submission_id, actor):
    assignment = require_assignment_staff(db, assignment_id, actor)
    submission = db.scalar(select(Submission).where(Submission.id == submission_id, Submission.assignment_id == assignment_id))
    if submission is None:
        raise HTTPException(404, "Submission not found")
    criteria = list(db.scalars(select(Rubric).where(Rubric.assignment_id == assignment_id)))
    types = {value(r.evaluation_type) for r in criteria}
    finalized = db.scalar(select(FinalGrade.id).where(FinalGrade.assignment_id == assignment_id, FinalGrade.submission_id == submission_id)) is not None
    approval = db.scalar(select(GradeAggregationApproval).where(
        GradeAggregationApproval.assignment_id == assignment_id,
        GradeAggregationApproval.configuration_version == assignment.grading_config_version,
    ))
    approved = len(list(db.scalars(select(TestCase.id).where(TestCase.assignment_id == assignment_id, TestCase.status == TestStatus.APPROVED))))
    engines = []
    for name, model, required in (("OBJECTIVE", ObjectiveGradingRun, "TEST" in types), ("LLM", LLMGradingRun, "LLM" in types)):
        run = db.scalar(select(model).where(model.assignment_id == assignment_id, model.submission_id == submission_id).order_by(model.queued_at.desc(), model.id.desc()).limit(1))
        blockers = []
        configured = False
        if name == "OBJECTIVE":
            try:
                settings = get_objective_grading_settings()
                configured = settings.api_enabled and settings.environment == "development"
            except GradingError:
                pass
            if not configured: blockers.append("Objective grading is disabled or its configuration is unavailable.")
            if value(submission.language) != "CPP": blockers.append("Objective execution supports C++ only.")
            if not approved: blockers.append("No approved objective tests are available.")
            if submission.status not in {"SUBMITTED", "FAILED"}: blockers.append("Submission state does not allow another objective run.")
        else:
            try:
                validate_configuration(get_llm_grading_settings())
                configured = True
            except GradingError:
                pass
            if not configured: blockers.append("LLM provider configuration is missing or invalid.")
        if not required: blockers.append("This engine is not required by the current rubric.")
        if "HYBRID" in types: blockers.append("HYBRID criteria need an explicit supported allocation; split them into TEST and LLM criteria.")
        if value(assignment.status) not in {"PUBLISHED", "CLOSED"}: blockers.append("Only published or closed assignments can be graded.")
        if finalized: blockers.append("This submission already has an immutable final grade.")
        if run and value(run.status) in {"QUEUED", "RUNNING"}: blockers.append("This engine already has an active run.")
        engines.append({"engine": name, "required": required, "configured": configured,
                        "worker_status": "UNKNOWN", "can_queue": not blockers, "blockers": blockers,
                        "latest_run": {"id": str(run.id), "status": value(run.status),
                                       "configuration_version": run.configuration_version} if run else None})
    return {"assignment_id": str(assignment_id), "submission_id": str(submission_id),
            "configuration_version": assignment.grading_config_version,
            "aggregation_approval": {"id": str(approval.id), "configuration_version": approval.configuration_version} if approval else None,
            "finalized": finalized, "engines": engines,
            "note": "Configuration checks do not establish Docker, provider connectivity, or worker liveness. Each dispatch creates one independent run; grades require separate finalization and release."}


@router.get("")
def read_workflow(assignment_id: UUID, submission_id: UUID, response: Response,
                  db: Session = Depends(get_db), actor: User = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    return workflow(db, assignment_id, submission_id, actor)


@router.post("/dispatch", status_code=202)
def dispatch(assignment_id: UUID, submission_id: UUID, data: DispatchRequest, response: Response,
             db: Session = Depends(get_db), actor: User = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    state = workflow(db, assignment_id, submission_id, actor)
    selected = next(e for e in state["engines"] if e["engine"] == data.engine)
    if not selected["can_queue"]:
        raise HTTPException(409, " ".join(selected["blockers"]))
    # Existing services recheck authorization, configuration, immutable state and active
    # runs under assignment locks. Preflight is advisory, never a concurrency guarantee.
    if data.engine == "OBJECTIVE":
        run = enqueue_objective_grading(db, assignment_id, submission_id, actor=actor, settings=get_objective_grading_settings())
    else:
        run = enqueue_llm_grading(db, assignment_id, submission_id, actor=actor, settings=get_llm_grading_settings())
    return {"engine": data.engine, "run_id": str(run.id), "status": value(run.status)}
