"""Mixed frozen leases must not starve recovery after the first queue page."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.llm_grading.config import LLMGradingSettings
from app.llm_grading.worker import LLMGradingWorker
from app.models import LLMGradingRun, Submission
from app.reliability.config import generation_snapshot


class NoProviderCalls:
    def generate(self, *_args, **_kwargs):
        raise AssertionError("Recovery must never call the model")


@pytest.mark.parametrize("last_run_age,expected_recovered", [(90, 1), (20, 0)], ids=["expired", "recent"])
def test_mixed_leases_scan_past_one_hundred_unexpired_jobs(
    db_session, objective_records, last_run_age, expected_recovered,
):
    runtime = LLMGradingSettings(
        provider="openai_compatible", model="mock-recovery-model", api_key="test-only-key",
        stale_after_seconds=7200,
    )
    short = LLMGradingSettings(
        provider="openai_compatible", model="mock-recovery-model", api_key="test-only-key",
        timeout_seconds=1, max_attempts=1, validation_attempts=1, stale_after_seconds=60,
    )
    rubric = [{"criterion_id": str(uuid4()), "name": "Readability", "description": "Use clear code.",
               "max_marks": "5.00", "weight": "100.00", "evaluation_type": "LLM"}]
    rubric_sha256 = hashlib.sha256(json.dumps(rubric, sort_keys=True, separators=(",", ":"),
                                             ensure_ascii=False).encode()).hexdigest()
    source = objective_records.submission.source_code
    now = datetime.now(timezone.utc)
    run_ids = []
    for index in range(101):
        # The global active-run partial index remains enforced: each running job
        # belongs to a different persisted submission.
        submission = Submission(
            assignment_id=objective_records.assignment.id,
            student_id=objective_records.submission.student_id, submission_number=index + 2,
            source_code=source, language=objective_records.submission.language, status="SUBMITTED",
        )
        db_session.add(submission)
        db_session.flush()
        identifier = uuid4()
        run_ids.append(identifier)
        is_last = index == 100
        db_session.add(LLMGradingRun(
            id=identifier, assignment_id=objective_records.assignment.id, submission_id=submission.id,
            status="RUNNING", provider=runtime.provider, model=runtime.model,
            prompt_version="llm-rubric-v1", rubric_snapshot=rubric, rubric_sha256=rubric_sha256,
            assignment_snapshot={"description": "Recovery fixture", "language": "CPP"},
            source_sha256=hashlib.sha256(source.encode()).hexdigest(), language="CPP",
            generation_config=generation_snapshot(short if is_last else runtime),
            queued_at=now - timedelta(seconds=130),
            started_at=now - timedelta(seconds=last_run_age if is_last else 120),
            claim_token=uuid4(), validated_criterion_count=0, attempt_count=0,
        ))
    db_session.commit()
    instance = LLMGradingWorker(runtime,
        session_factory=sessionmaker(bind=db_session.get_bind(), expire_on_commit=False),
        provider=NoProviderCalls())
    assert instance.recover_stale_runs() == expected_recovered
    db_session.expire_all()
    runs = {run.id: run for run in db_session.scalars(select(LLMGradingRun))}
    assert all(runs[identifier].status == "RUNNING" for identifier in run_ids[:100])
    last = runs[run_ids[-1]]
    assert last.status == ("QUEUED" if expected_recovered else "RUNNING")
    assert last.llm_raw_score is None and not last.results
    if expected_recovered:
        assert last.error_category == "WORKER_INTERRUPTED" and last.claim_token is None
    assert instance.recover_stale_runs() == 0
