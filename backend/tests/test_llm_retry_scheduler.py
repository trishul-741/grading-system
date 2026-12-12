"""Durable retries use controlled time and synthetic provider outcomes."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.llm_grading.errors import ProviderError
from app.llm_grading.provider import ProviderResponse
from app.models import Submission
from app.models.llm_grading import LLMGradingRun, LLMProviderQuota
from app.reliability.config import generation_snapshot, settings_for_snapshot
from app.schemas.llm_grading import LLMGradingRunResponse
from app.services.llm_grading_service import enqueue_llm_grading
from test_llm_worker import llm_job, llm_settings, load_run, response_for, SequenceProvider, worker_for


@pytest.fixture
def clock(monkeypatch):
    import app.llm_grading.worker as worker_module
    current = [datetime.now(timezone.utc) + timedelta(seconds=1)]

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return current[0]

    monkeypatch.setattr(worker_module, "datetime", Clock)

    def advance(seconds):
        current[0] += timedelta(seconds=seconds)

    return advance


@pytest.mark.parametrize("llm_settings", [{"retry_base_seconds": 10}], indirect=True)
def test_persisted_backoff_exhausts_across_restarts(clock, db_session, llm_job, llm_settings):
    _, _, run_id = llm_job
    provider = SequenceProvider(*[
        ProviderError("PROVIDER_RATE_LIMIT", "raw-secret-must-not-be-saved", True,
                      http_status=429, request_id=f"request-{number}")
        for number in range(3)
    ])
    first = worker_for(db_session, llm_settings, provider)
    assert first.run_once()
    assert not first.run_once()
    run = load_run(db_session, run_id)
    assert run.status == "QUEUED" and run.provider_attempt_count == 1
    clock(10)
    restarted = worker_for(db_session, llm_settings, provider)
    assert restarted.run_once()
    clock(19)
    assert not restarted.run_once()
    clock(1)
    assert worker_for(db_session, llm_settings, provider).run_once()
    run = load_run(db_session, run_id)
    assert run.status == "FAILED" and run.failure_kind == "PROVIDER"
    assert run.attempt_count == 3 and run.llm_percentage is None
    assert len(run.attempts) == 3
    assert [attempt.request_id for attempt in run.attempts] == ["request-0", "request-1", "request-2"]
    assert all(attempt.http_status == 429 for attempt in run.attempts)
    assert "raw-secret" not in LLMGradingRunResponse.model_validate(run).model_dump_json()
    clock(86400)
    assert not restarted.run_once()
    assert len(provider.calls) == 3


def test_daily_cooldown_survives_restart(clock, db_session, llm_job, llm_settings):
    _, rubric, run_id = llm_job
    provider = SequenceProvider(
        ProviderError("PROVIDER_RATE_LIMIT", "rate limit", True, 86400, http_status=429),
        response_for(rubric),
    )
    assert worker_for(db_session, llm_settings, provider).run_once()
    clock(86399)
    assert not worker_for(db_session, llm_settings, provider).run_once()
    clock(1)
    restarted = worker_for(db_session, llm_settings, provider)
    assert restarted.run_once()
    run = load_run(db_session, run_id)
    assert run.status == "COMPLETED" and run.id == run_id
    assert run.attempts[0].retry_after_seconds == 86400
    assert run.attempts[0].outcome == "PROVIDER_FAILURE"
    assert run.attempts[1].outcome == "VALIDATED"
    assert not restarted.run_once()
    restarted.process_run(run_id)
    assert len(provider.calls) == 2 and len(run.results) == 1


@pytest.mark.parametrize("llm_settings", [{"retry_base_seconds": 10}], indirect=True)
def test_json_generation_retry_keeps_original_failure_and_run_identity(clock, db_session, llm_job, llm_settings):
    _, rubric, run_id = llm_job
    provider = SequenceProvider(
        ProviderError("PROVIDER_JSON_VALIDATION", "json_validate_failed", True,
                      http_status=400, response_sha256="a" * 64),
        response_for(rubric),
    )
    assert worker_for(db_session, llm_settings, provider).run_once()
    run = load_run(db_session, run_id)
    assert run.status == "QUEUED"
    assert run.attempts[0].http_status == 400
    assert run.attempts[0].error_category == "PROVIDER_JSON_VALIDATION"
    assert run.attempts[0].response_sha256 == "a" * 64
    assert not worker_for(db_session, llm_settings, provider).run_once()
    clock(10)
    assert worker_for(db_session, llm_settings, provider).run_once()
    run = load_run(db_session, run_id)
    assert run.id == run_id and run.status == "COMPLETED"
    assert len(run.attempts) == 2 and len(run.results) == 1
    assert not worker_for(db_session, llm_settings, provider).run_once()


@pytest.mark.parametrize("llm_settings", [{"retry_max_delay_seconds": 60}], indirect=True)
def test_excessive_cooldown_retains_evidence_and_stops(clock, db_session, llm_job, llm_settings):
    run_id = llm_job[2]
    provider = SequenceProvider(ProviderError("PROVIDER_RATE_LIMIT", "limited", True, 86400, http_status=429))
    assert worker_for(db_session, llm_settings, provider).run_once()
    run = load_run(db_session, run_id)
    assert run.status == "FAILED" and run.failure_kind == "PROVIDER"
    assert run.attempts[0].retry_after_seconds == 86400
    assert run.next_attempt_at is None and len(provider.calls) == 1


def test_elapsed_deadline_terminates_without_another_request(clock, db_session, llm_job, llm_settings):
    run_id = llm_job[2]
    provider = SequenceProvider(ProviderError("PROVIDER_RATE_LIMIT", "limited", True, 30))
    assert worker_for(db_session, llm_settings, provider).run_once()
    run = load_run(db_session, run_id)
    run.retry_deadline_at = datetime.now(timezone.utc)
    db_session.commit()
    assert worker_for(db_session, llm_settings, provider).run_once()
    run = load_run(db_session, run_id)
    assert run.status == "FAILED" and run.error_category == "RETRY_EXHAUSTED"
    assert len(provider.calls) == 1 and run.attempts[0].error_category == "PROVIDER_RATE_LIMIT"


def test_quota_and_usage_are_persisted_and_shared(clock, db_session, llm_job, llm_settings, users):
    records, rubric, run_id = llm_job
    quota = {"remaining_requests": 0, "limit_requests": 1000,
             "remaining_tokens": 77, "reset_requests_seconds": 120}
    response = ProviderResponse(response_for(rubric), "request-success",
                                {"prompt_tokens": 30, "completion_tokens": 20, "total_tokens": 50}, quota)

    class Provider:
        def generate(self, *_args, **_kwargs):
            return response

    assert worker_for(db_session, llm_settings, Provider()).run_once()
    run = load_run(db_session, run_id)
    assert run.token_usage["total_tokens"] == 50
    assert {key: run.quota_snapshot[key] for key in quota} == quota
    assert run.attempts[0].quota_snapshot == run.quota_snapshot
    assert run.quota_snapshot["observed_at"]
    assert run.attempts[0].token_usage["prompt_tokens"] == 30
    other = Submission(assignment_id=records.assignment.id, student_id=records.submission.student_id,
                       submission_number=2, source_code=records.submission.source_code,
                       language=records.submission.language)
    db_session.add(other)
    db_session.commit()
    second = enqueue_llm_grading(db_session, records.assignment.id, other.id,
                                actor=users["instructor"], settings=llm_settings)
    second_id = second.id
    assert not worker_for(db_session, llm_settings, Provider()).run_once()
    clock(120)
    assert worker_for(db_session, llm_settings, Provider()).run_once()
    assert load_run(db_session, second_id).status == "COMPLETED"
    assert db_session.scalar(select(LLMProviderQuota)).quota_snapshot["remaining_requests"] == 0


def test_duplicate_completed_request_returns_same_identity(db_session, llm_job, llm_settings, users):
    records, rubric, run_id = llm_job
    provider = SequenceProvider(response_for(rubric))
    assert worker_for(db_session, llm_settings, provider).run_once()
    previous = load_run(db_session, run_id)
    # The comparison also covers completed runs created before identity keys existed.
    previous.identity_key = None
    db_session.commit()
    repeated = enqueue_llm_grading(db_session, records.assignment.id, records.submission.id,
                                  actor=users["instructor"], settings=llm_settings)
    assert repeated.id == run_id and repeated.status == "COMPLETED"
    assert len(list(db_session.scalars(select(LLMGradingRun)))) == 1
    assert len(provider.calls) == 1


def test_configuration_change_creates_fresh_successful_identity(db_session, llm_job, llm_settings, users):
    records, rubric, run_id = llm_job
    provider = SequenceProvider(response_for(rubric), response_for(rubric))
    worker = worker_for(db_session, llm_settings, provider)
    assert worker.run_once()
    original_identity = load_run(db_session, run_id).identity_key
    records.assignment.grading_config_version += 1
    db_session.commit()

    fresh = enqueue_llm_grading(db_session, records.assignment.id, records.submission.id,
                               actor=users["instructor"], settings=llm_settings)
    fresh_id = fresh.id
    assert fresh_id != run_id
    assert fresh.identity_key != original_identity
    assert fresh.configuration_version == records.assignment.grading_config_version
    assert worker.run_once()
    assert load_run(db_session, fresh_id).status == "COMPLETED"
    assert load_run(db_session, run_id).status == "COMPLETED"
    repeated = enqueue_llm_grading(db_session, records.assignment.id, records.submission.id,
                                  actor=users["instructor"], settings=llm_settings)
    assert repeated.id == fresh_id
    assert len(provider.calls) == 2


def test_legacy_generation_snapshots_receive_fixed_retry_defaults(llm_settings):
    snapshot = generation_snapshot(llm_settings)
    del snapshot["retry_max_delay_seconds"]
    del snapshot["retry_max_elapsed_seconds"]
    settings = settings_for_snapshot(snapshot, llm_settings)
    assert settings.retry_max_delay_seconds == 86400
    assert settings.retry_max_elapsed_seconds == 172800


@pytest.mark.parametrize("llm_settings", [{"retry_max_elapsed_seconds": 60}], indirect=True)
def test_initially_queued_run_expires_during_shared_cooldown(clock, db_session, llm_job, llm_settings):
    run_id = llm_job[2]
    provider = SequenceProvider()
    consumer = worker_for(db_session, llm_settings, provider)
    db_session.add(LLMProviderQuota(scope_key=consumer._quota_scope,
                                   blocked_until=datetime.now(timezone.utc) + timedelta(seconds=120)))
    db_session.commit()
    assert not consumer.run_once()
    clock(61)
    assert consumer.run_once()
    run = load_run(db_session, run_id)
    assert run.status == "FAILED" and run.error_category == "RETRY_EXHAUSTED"
    assert run.attempt_count == 0 and not provider.calls


def test_stale_request_keeps_attempt_budget_and_fences_late_worker(clock, db_session, llm_job, llm_settings):
    run_id = llm_job[2]
    first = worker_for(db_session, llm_settings, SequenceProvider())
    assert first.claim_next() == run_id
    first._record_attempt(run_id, llm_settings)
    clock(llm_settings.stale_after_seconds + 1)
    restarted = worker_for(db_session, llm_settings, SequenceProvider())
    assert restarted.recover_stale_runs() == 1
    run = load_run(db_session, run_id)
    assert run.status == "QUEUED" and run.attempt_count == 1
    assert run.attempts[0].outcome == "INTERRUPTED"
    first.process_run(run_id)
    assert load_run(db_session, run_id).status == "QUEUED"
