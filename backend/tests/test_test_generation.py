"""Generation, reference checking, retries, and approval are tested independently."""

from datetime import datetime, timedelta, timezone
import json
from uuid import UUID

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.enums import TestStatus as CaseStatus, TestVisibility as CaseVisibility
from app.execution.models import ExecutionResult, ExecutionStatus
from app.llm_grading.errors import ProviderError
from app.models import ReferenceSolution, TestCase as Case
from app.models.llm_grading import LLMProviderQuota
from app.models.test_generation import TestGenerationJob as GenerationJob
from app.schemas.test_generation import TestGenerationRequest as GenerationRequest
from app.services.test_case_service import approve_test_case, get_test_cases
from app.services.test_generation_service import enqueue_test_generation
from app.test_generation.worker import TestGenerationWorker as GenerationWorker
from test_llm_worker import llm_settings, SequenceProvider


@pytest.fixture
def generation_records(db_session, objective_records, llm_settings, monkeypatch):
    reference = ReferenceSolution(assignment_id=objective_records.assignment.id,
                                  language=objective_records.assignment.language, source_code="reference-only-source")
    db_session.add(reference)
    db_session.commit()
    monkeypatch.setattr("app.services.test_generation_service.get_llm_grading_settings", lambda: llm_settings)
    objective_records.reference = reference
    return objective_records


def enqueue(db_session, records, users, **values):
    return enqueue_test_generation(db_session, records.assignment.id, GenerationRequest(**values), actor=users["instructor"])


def load(db_session, job_id):
    db_session.expire_all()
    return db_session.get(GenerationJob, job_id)


def response(*inputs):
    return json.dumps({"tests": [{"input": value, "category": "EDGE"} for value in inputs]})


class ReferenceExecution:
    def __init__(self, *, status=ExecutionStatus.SUCCESS):
        self.calls = []
        self.status = status

    def execute(self, request):
        self.calls.append(request)
        if self.status != ExecutionStatus.SUCCESS:
            return ExecutionResult(status=self.status, error="Reference failed", exit_code=1)
        return ExecutionResult(status=ExecutionStatus.SUCCESS, exit_code=0, stdout="oracle:" + request.input_data)


def worker(db_session, llm_settings, provider, execution=None):
    return GenerationWorker(session_factory=sessionmaker(bind=db_session.get_bind(), expire_on_commit=False),
                            settings=llm_settings, provider=provider, execution=execution or ReferenceExecution())


def test_generated_cases_use_reference_outputs_and_require_instructor_approval(db_session, generation_records, users, llm_settings):
    records = generation_records
    version = records.assignment.grading_config_version
    job_id = enqueue(db_session, records, users).id
    provider, execution = SequenceProvider(response("2\n", "3\n")), ReferenceExecution()
    consumer = worker(db_session, llm_settings, provider, execution)
    assert consumer.run_once()
    completed = load(db_session, job_id)
    assert completed.status == "COMPLETED" and completed.attempt_count == 1
    assert len(completed.generated_test_ids) == len(execution.calls) == 2
    assert completed.attempts[0]["token_usage"]["total_tokens"] == 50
    assert "reference-only-source" in provider.calls[0][0][1]["content"]
    assert "objective-private-source" not in provider.calls[0][0][1]["content"]
    cases = [db_session.get(Case, UUID(test_id)) for test_id in completed.generated_test_ids]
    assert all(case.status == CaseStatus.VALIDATED and case.visibility == CaseVisibility.HIDDEN for case in cases)
    assert {case.expected_output for case in cases} == {"oracle:2\n", "oracle:3\n"}
    assert all(case.source.value == "LLM" for case in cases)
    assert records.assignment.grading_config_version == version
    assert get_test_cases(db_session, records.assignment.id, actor=users["student"]) == []
    approved = approve_test_case(db_session, cases[0], actor=users["instructor"])
    assert approved.status == CaseStatus.APPROVED
    assert records.assignment.grading_config_version == version + 1
    assert not consumer.run_once()
    assert len(provider.calls) == 1


def test_duplicate_inputs_are_skipped_and_completed_request_is_idempotent(db_session, generation_records, users, llm_settings):
    records = generation_records
    records.add_test("2\n", "existing-output")
    request = GenerationRequest()
    first = enqueue_test_generation(db_session, records.assignment.id, request, actor=users["instructor"])
    job_id = first.id
    assert enqueue_test_generation(db_session, records.assignment.id, request, actor=users["instructor"]).id == job_id
    assert worker(db_session, llm_settings, SequenceProvider(response("2\r\n", "3\n", "3\r\n"))).run_once()
    completed = load(db_session, job_id)
    assert len(completed.generated_test_ids) == 1 and completed.skipped_duplicates == 2
    repeated = enqueue_test_generation(db_session, records.assignment.id, request, actor=users["instructor"])
    assert repeated.id == job_id and repeated.status == "COMPLETED"
    assert db_session.query(Case).count() == 2


def test_missing_reference_and_overlapping_generation_are_rejected(db_session, objective_records, users, llm_settings, monkeypatch):
    monkeypatch.setattr("app.services.test_generation_service.get_llm_grading_settings", lambda: llm_settings)
    with pytest.raises(HTTPException) as missing:
        enqueue(db_session, objective_records, users)
    assert missing.value.status_code == 409
    db_session.add(ReferenceSolution(assignment_id=objective_records.assignment.id, source_code="reference", language="CPP"))
    db_session.commit()
    enqueue(db_session, objective_records, users)
    with pytest.raises(HTTPException) as active:
        enqueue(db_session, objective_records, users)
    assert active.value.status_code == 409


@pytest.mark.parametrize("outcome", ["not-json", '{"tests":[]}', '{"tests":[{"input":"2","category":"EDGE","expected_output":"hallucinated"}]}'])
def test_invalid_generation_never_creates_partial_tests(db_session, generation_records, users, llm_settings, outcome):
    job_id = enqueue(db_session, generation_records, users).id
    assert worker(db_session, llm_settings, SequenceProvider(outcome)).run_once()
    assert load(db_session, job_id).status == "FAILED"
    assert db_session.query(Case).count() == 0


@pytest.mark.parametrize("status", [ExecutionStatus.COMPILE_ERROR, ExecutionStatus.TIMEOUT, ExecutionStatus.SYSTEM_ERROR])
def test_reference_failures_are_separate_from_grading_failures(db_session, generation_records, users, llm_settings, status):
    job_id = enqueue(db_session, generation_records, users).id
    assert worker(db_session, llm_settings, SequenceProvider(response("2\n")), ReferenceExecution(status=status)).run_once()
    failed = load(db_session, job_id)
    assert failed.status == "FAILED" and failed.error_category == "REFERENCE_" + status.value
    assert failed.failure_kind == ("SYSTEM" if status == ExecutionStatus.SYSTEM_ERROR else "REFERENCE")
    if status == ExecutionStatus.COMPILE_ERROR:
        assert "complete program" in failed.error_message
        assert "main()" in failed.error_message
    assert db_session.query(Case).count() == 0
    assert generation_records.submission.status == "SUBMITTED"


def test_reference_edit_during_generation_discards_batch(db_session, generation_records, users, llm_settings):
    job_id = enqueue(db_session, generation_records, users).id

    def change_reference():
        generation_records.reference.source_code = "changed solution"
        db_session.commit()

    provider = SequenceProvider(response("2\n"), callback=change_reference)
    assert worker(db_session, llm_settings, provider).run_once()
    assert load(db_session, job_id).error_category == "INPUTS_CHANGED"
    assert db_session.query(Case).count() == 0


def test_rate_limit_persists_evidence_and_resumes_same_job_after_cooldown(db_session, generation_records, users, llm_settings):
    job_id = enqueue(db_session, generation_records, users).id
    provider = SequenceProvider(ProviderError("PROVIDER_RATE_LIMIT", "private-provider-message", True, 60, http_status=429), response("2\n"))
    assert worker(db_session, llm_settings, provider).run_once()
    queued = load(db_session, job_id)
    assert queued.status == "QUEUED" and queued.attempt_count == 1
    assert queued.attempts[0]["http_status"] == 429
    assert queued.attempts[0]["retry_after_seconds"] == 60
    assert "private-provider-message" not in json.dumps(queued.attempts)
    assert not worker(db_session, llm_settings, provider).run_once()
    queued.next_attempt_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    quota = db_session.scalar(select(LLMProviderQuota))
    quota.blocked_until = queued.next_attempt_at
    db_session.commit()
    assert worker(db_session, llm_settings, provider).run_once()
    completed = load(db_session, job_id)
    assert completed.status == "COMPLETED" and completed.attempt_count == 2
    assert len(completed.attempts) == 2


def test_retries_stop_at_configured_limit(db_session, generation_records, users, llm_settings):
    job_id = enqueue(db_session, generation_records, users).id
    provider = SequenceProvider(*[ProviderError("PROVIDER_TIMEOUT", "timed out", True) for _ in range(3)])
    consumer = worker(db_session, llm_settings, provider)
    for _ in range(3):
        assert consumer.run_once()
    failed = load(db_session, job_id)
    assert failed.status == "FAILED" and failed.attempt_count == 3
    assert failed.failure_kind == "PROVIDER"
    assert not consumer.run_once()
    assert len(failed.attempts) == len(provider.calls) == 3


@pytest.mark.parametrize("role", ["student", "ta", "other_instructor"])
def test_generation_is_restricted_to_assignment_manager(client, token_for, generation_records, users, role):
    path = f"/assignments/{generation_records.assignment.id}/test-generation/"
    client.headers["Authorization"] = "Bearer " + token_for(users[role])
    assert client.post(path, json={"count": 2}).status_code in (403, 404)
    assert client.get(path).status_code in (403, 404)


def test_generation_api_queues_without_exposing_reference_source(client, generation_records):
    path = f"/assignments/{generation_records.assignment.id}/test-generation/"
    queued = client.post(path, json={"count": 2})
    assert queued.status_code == 202, queued.text
    assert queued.json()["status"] == "QUEUED"
    assert "reference-only-source" not in queued.text
    assert "generation_config" not in queued.json()
    assert client.get(path).json()[0]["id"] == queued.json()["id"]
    assert client.post(path, json={"count": 11}).status_code == 422
    assert client.post(path, json={"count": 2, "categories": []}).status_code == 422


def test_expired_job_stops_without_provider_call(db_session, generation_records, users, llm_settings):
    job = enqueue(db_session, generation_records, users)
    job_id = job.id
    job.retry_deadline_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()
    provider = SequenceProvider()
    assert not worker(db_session, llm_settings, provider).run_once()
    assert load(db_session, job_id).error_category == "RETRY_EXHAUSTED"
    assert provider.calls == []


def test_excessive_retry_after_stops_and_preserves_original_evidence(db_session, generation_records, users, llm_settings):
    job_id = enqueue(db_session, generation_records, users).id
    provider = SequenceProvider(ProviderError("PROVIDER_RATE_LIMIT", "limited", True, 604801, http_status=429))
    assert worker(db_session, llm_settings, provider).run_once()
    failed = load(db_session, job_id)
    assert failed.status == "FAILED" and failed.next_attempt_at is None
    assert failed.attempts[0]["retry_after_seconds"] == 604801
    assert failed.attempts[0]["http_status"] == 429


def test_interrupted_worker_resumes_with_a_new_claim_without_duplicate_cases(db_session, generation_records, users, llm_settings):
    job = enqueue(db_session, generation_records, users)
    job_id = job.id
    job.status = "RUNNING"
    job.started_at = datetime.now(timezone.utc) - timedelta(seconds=llm_settings.stale_after_seconds + 1)
    job.attempt_count = 1
    db_session.commit()
    provider = SequenceProvider(response("2\n"))
    assert worker(db_session, llm_settings, provider).run_once()
    completed = load(db_session, job_id)
    assert completed.status == "COMPLETED" and completed.attempt_count == 2
    assert completed.attempts[0]["outcome"] == "WORKER_INTERRUPTED"
    assert db_session.query(Case).count() == 1


def test_incompatible_frozen_configuration_fails_without_blocking_queue(db_session, generation_records, users, llm_settings):
    job = enqueue(db_session, generation_records, users)
    job_id = job.id
    job.generation_config = {**job.generation_config, "base_url": "https://other.example.test/v1"}
    db_session.commit()
    provider = SequenceProvider()
    assert not worker(db_session, llm_settings, provider).run_once()
    assert load(db_session, job_id).error_category == "CONFIGURATION_UNAVAILABLE"
    assert provider.calls == []


def test_failure_partway_through_reference_checks_saves_no_partial_batch(db_session, generation_records, users, llm_settings):
    job_id = enqueue(db_session, generation_records, users).id

    class FailsSecondExecution(ReferenceExecution):
        def execute(self, request):
            if self.calls:
                return ExecutionResult(status=ExecutionStatus.TIMEOUT, error="Timed out")
            return super().execute(request)

    assert worker(db_session, llm_settings, SequenceProvider(response("2\n", "3\n")), FailsSecondExecution()).run_once()
    assert load(db_session, job_id).status == "FAILED"
    assert db_session.query(Case).count() == 0


def test_previous_prompt_jobs_keep_their_original_instructions(db_session, generation_records, users, llm_settings):
    job = enqueue(db_session, generation_records, users)
    job_id = job.id
    job.prompt_version = "reference-test-generation-v1"
    db_session.commit()
    provider = SequenceProvider(response("2\n"))
    assert worker(db_session, llm_settings, provider).run_once()
    assert load(db_session, job_id).status == "COMPLETED"
    assert "Before returning, check every array length" not in provider.calls[0][0][0]["content"]


def test_request_identity_cannot_be_reused_for_different_options(db_session, generation_records, users):
    request = GenerationRequest(count=2)
    enqueue_test_generation(db_session, generation_records.assignment.id, request, actor=users["instructor"])
    with pytest.raises(HTTPException) as conflict:
        enqueue_test_generation(db_session, generation_records.assignment.id,
                                request.model_copy(update={"count": 3}), actor=users["instructor"])
    assert conflict.value.status_code == 409
