"""Snapshot an instructor's reference solution for a bounded worker job."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.authorization import require_assignment_manage
from app.execution.languages import get_language_config, UnsupportedLanguageError
from app.llm_grading.config import get_llm_grading_settings, validate_configuration
from app.models.reference_solution import ReferenceSolution
from app.models.test_case import TestCase
from app.models.test_generation import TestGenerationJob
from app.models.user import User
from app.reliability.config import generation_snapshot
from app.schemas.test_generation import TestGenerationRequest
from app.services.grading_configuration import lock_assignment_configuration


LEGACY_PROMPT_VERSION = "reference-test-generation-v1"
PROMPT_VERSION = "reference-test-generation-v2"


def reference_snapshot(assignment, reference) -> dict:
    return {
        "description": assignment.description,
        "constraints": assignment.constraints,
        "input_format": assignment.input_format,
        "output_format": assignment.output_format,
        "language": assignment.language.value,
        "reference_language": reference.language.value,
        "reference_id": str(reference.id),
        "reference_source": reference.source_code,
        "reference_sha256": hashlib.sha256(reference.source_code.encode("utf-8")).hexdigest(),
    }


def enqueue_test_generation(db: Session, assignment_id: UUID, data: TestGenerationRequest, *, actor: User, settings=None) -> TestGenerationJob:
    try:
        require_assignment_manage(db, assignment_id, actor)
        assignment = lock_assignment_configuration(db, assignment_id)
        previous = db.scalar(select(TestGenerationJob).where(
            TestGenerationJob.assignment_id == assignment_id, TestGenerationJob.request_id == data.request_id,
        ))
        if previous is not None:
            if previous.input_snapshot["request"] != data.model_dump(mode="json", exclude={"request_id"}):
                raise HTTPException(409, "Request ID was already used for different generation options")
            db.commit()
            return previous
        if db.scalar(select(TestGenerationJob.id).where(
            TestGenerationJob.assignment_id == assignment_id,
            TestGenerationJob.status.in_(["QUEUED", "RUNNING"]),
        )) is not None:
            raise HTTPException(409, "Test generation is already active for this assignment")
        settings = settings or get_llm_grading_settings()
        validate_configuration(settings)
        reference = db.scalar(select(ReferenceSolution).where(ReferenceSolution.assignment_id == assignment_id))
        if reference is None:
            raise HTTPException(409, "Add the instructor reference solution before generating tests")
        if reference.language != assignment.language:
            raise HTTPException(409, "Reference solution language must match the assignment")
        try:
            get_language_config(reference.language)
        except UnsupportedLanguageError:
            raise HTTPException(422, "Reference execution currently supports C++ assignments") from None
        if len(reference.source_code.encode("utf-8")) > settings.max_source_bytes:
            raise HTTPException(422, "Reference solution exceeds the configured source limit")
        snapshot = reference_snapshot(assignment, reference)
        existing = list(db.scalars(select(TestCase.input).where(TestCase.assignment_id == assignment_id)
                                  .order_by(TestCase.created_at.desc(), TestCase.id).limit(50)))
        snapshot.update({"request": data.model_dump(mode="json", exclude={"request_id"}), "existing_inputs": existing})
        if len(json.dumps(snapshot, ensure_ascii=False).encode("utf-8")) > settings.max_snapshot_bytes:
            raise HTTPException(422, "Test-generation context exceeds the configured limit")
        now = datetime.now(timezone.utc)
        job = TestGenerationJob(
            assignment_id=assignment_id, requested_by=actor.id, request_id=data.request_id,
            status="QUEUED", prompt_version=PROMPT_VERSION, input_snapshot=snapshot,
            generation_config=generation_snapshot(settings), queued_at=now,
            retry_deadline_at=now + timedelta(seconds=settings.retry_max_elapsed_seconds),
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        return job
    except Exception:
        db.rollback()
        raise


def list_test_generation_jobs(db: Session, assignment_id: UUID, *, actor: User) -> list[TestGenerationJob]:
    require_assignment_manage(db, assignment_id, actor)
    return list(db.scalars(select(TestGenerationJob).where(TestGenerationJob.assignment_id == assignment_id)
                           .order_by(TestGenerationJob.queued_at.desc(), TestGenerationJob.id).limit(10)))
