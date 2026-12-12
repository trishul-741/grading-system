"""Independent-session worker tests with deterministic providers, never a paid API."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import threading

import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.enums import EvaluationType
from app.llm_grading.config import LLMGradingSettings
from app.llm_grading.errors import ProviderError
from app.models import Rubric, Submission


@pytest.fixture
def llm_settings(request):
    settings = LLMGradingSettings(
        provider="openai_compatible", model="mock-model-for-tests", api_key="test-only-secret",
        retry_base_seconds=0, max_attempts=3, validation_attempts=2,
    )
    return settings.model_copy(update=getattr(request, "param", {}))


@pytest.fixture
def llm_job(db_session, objective_records, users, llm_settings):
    from app.services.llm_grading_service import enqueue_llm_grading

    rubric = Rubric(
        assignment_id=objective_records.assignment.id, criterion="Readability",
        description="Use clear names and small functions.", max_marks=Decimal("5.00"),
        weight=Decimal("100.00"), evaluation_type=EvaluationType.LLM,
    )
    db_session.add(rubric)
    db_session.commit()
    run = enqueue_llm_grading(
        db_session, objective_records.assignment.id, objective_records.submission.id,
        actor=users["instructor"], settings=llm_settings,
    )
    return objective_records, rubric, run.id


def response_for(rubric, *, awarded_marks=3.5):
    return json.dumps({"criteria": [{
        "criterion_id": str(rubric.id), "awarded_marks": awarded_marks, "max_marks": 5,
        "explanation": "The implementation is compact but provides little decomposition.",
        "evidence": [{"kind": "DIRECT", "line_start": 1, "line_end": 1,
                      "excerpt": "int main()", "description": "The sole function is main."}],
        "suggestions": ["Extract a named helper when the implementation grows."],
        "evidence_sufficient": True,
    }]})


class SequenceProvider:
    """Each response is explicitly mocked; no request reaches a network."""

    def __init__(self, *outcomes, callback=None):
        self.outcomes = list(outcomes)
        self.calls = []
        self.callback = callback

    def generate(self, messages, *, schema):
        from app.llm_grading.provider import ProviderResponse

        self.calls.append((messages, schema))
        if self.callback:
            self.callback()
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return ProviderResponse(
            content=outcome, request_id="mock-request-1",
            usage={"prompt_tokens": 20, "completion_tokens": 30, "total_tokens": 50},
        )


def worker_for(db_session, llm_settings, provider):
    from app.llm_grading.worker import LLMGradingWorker

    return LLMGradingWorker(
        llm_settings,
        session_factory=sessionmaker(bind=db_session.get_bind(), expire_on_commit=False),
        provider=provider,
    )


def load_run(db_session, run_id):
    from app.models.llm_grading import LLMGradingRun

    db_session.expire_all()
    return db_session.get(LLMGradingRun, run_id)


def test_queued_legacy_run_uses_its_original_prompt(db_session, llm_job, llm_settings):
    records, rubric, run_id = llm_job
    run = load_run(db_session, run_id)
    run.prompt_version = "llm-rubric-v1"
    db_session.commit()
    provider = SequenceProvider(response_for(rubric))
    assert worker_for(db_session, llm_settings, provider).run_once()
    assert load_run(db_session, run_id).status == "COMPLETED"
    assert "source_lines" not in json.loads(provider.calls[0][0][1]["content"])


def test_worker_validates_and_persists_independent_scores(db_session, llm_job, llm_settings):
    records, rubric, run_id = llm_job
    provider = SequenceProvider(response_for(rubric))
    assert worker_for(db_session, llm_settings, provider).run_once()
    run = load_run(db_session, run_id)
    assert run.status == "COMPLETED"
    assert run.validated_criterion_count == len(run.results) == 1
    assert run.llm_raw_score == Decimal("3.50")
    assert run.llm_maximum_score == Decimal("5.00")
    assert run.llm_percentage == Decimal("70.000")
    assert run.results[0].evidence[0]["excerpt"] == "int main()"
    assert run.results[0].criterion_id_snapshot == rubric.id
    assert run.provider_request_id == "mock-request-1"
    assert run.token_usage["total_tokens"] == 50
    assert run.started_at and run.completed_at
    assert db_session.get(Submission, records.submission.id).status == "SUBMITTED"
    from app.models.objective_grading import ObjectiveGradingRun
    assert not list(db_session.scalars(select(ObjectiveGradingRun)))


@pytest.mark.parametrize("llm_settings", [{
    "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "max_attempts": 1, "validation_attempts": 1,
}], indirect=True)
@pytest.mark.parametrize("case", [
    "valid", "marks", "uuid", "missing", "duplicate", "oversize", "excerpt", "extra",
])
def test_gemini_worker_keeps_local_validation_and_persistence_guards(
    db_session, llm_job, llm_settings, monkeypatch, case,
):
    from app.llm_grading.provider import OpenAICompatibleProvider
    from test_llm_provider import envelope, transport

    _, rubric, run_id = llm_job
    value = json.loads(response_for(rubric))
    criterion = value["criteria"][0]
    if case == "marks":
        criterion["awarded_marks"] = 5.01
    elif case == "uuid":
        criterion["criterion_id"] = "00000000-0000-0000-0000-000000000001"
    elif case == "missing":
        value["criteria"] = []
    elif case == "duplicate":
        value["criteria"].append(criterion)
    elif case == "oversize":
        criterion["evidence"] *= 11
    elif case == "excerpt":
        criterion["evidence"][0]["excerpt"] = "not in the submitted code"
    elif case == "extra":
        criterion["confidence"] = 1

    captured = transport(monkeypatch, envelope(json.dumps(value)))
    assert worker_for(db_session, llm_settings, OpenAICompatibleProvider(llm_settings)).run_once()
    sent_schema = json.loads(captured["request"].data)["response_format"]["json_schema"]["schema"]
    assert "maxItems" not in sent_schema["properties"]["criteria"]
    run = load_run(db_session, run_id)
    assert run.attempt_count == 1
    if case == "valid":
        assert run.status == "COMPLETED"
        assert run.llm_raw_score == Decimal("3.50")
        assert run.llm_maximum_score == Decimal("5.00")
        assert run.llm_percentage == Decimal("70.0000")
        assert len(run.results) == run.validated_criterion_count == 1
    else:
        assert run.status == "FAILED" and run.error_category == "INVALID_RESPONSE"
        assert run.llm_raw_score is run.llm_maximum_score is run.llm_percentage is None
        assert not run.results and run.validated_criterion_count == 0


def test_worker_claim_attempt_response_and_completion_lock_assignment_first(
    db_session, llm_job, llm_settings, monkeypatch,
):
    import app.llm_grading.worker as worker_module

    records, rubric, _ = llm_job
    original_lock = worker_module.lock_assignment_configuration
    locked_assignments = []

    def track_assignment_lock(session, assignment_id):
        locked_assignments.append(assignment_id)
        return original_lock(session, assignment_id)

    monkeypatch.setattr(worker_module, "lock_assignment_configuration", track_assignment_lock)
    assert worker_for(db_session, llm_settings, SequenceProvider(response_for(rubric))).run_once()

    assert locked_assignments == [records.assignment.id] * 5


def test_worker_failure_persistence_locks_assignment_first(
    db_session, llm_job, llm_settings, monkeypatch,
):
    import app.llm_grading.worker as worker_module

    records, _, _ = llm_job
    original_lock = worker_module.lock_assignment_configuration
    locked_assignments = []

    def track_assignment_lock(session, assignment_id):
        locked_assignments.append(assignment_id)
        return original_lock(session, assignment_id)

    monkeypatch.setattr(worker_module, "lock_assignment_configuration", track_assignment_lock)
    provider = SequenceProvider(ProviderError("PROVIDER_AUTHENTICATION", "Provider authentication failed."))
    assert worker_for(db_session, llm_settings, provider).run_once()

    assert locked_assignments == [records.assignment.id] * 4
    run = load_run(db_session, llm_job[2])
    assert run.status == "FAILED" and run.llm_raw_score is None


@pytest.mark.parametrize("category", ["PROVIDER_TIMEOUT", "PROVIDER_RATE_LIMIT", "PROVIDER_UNAVAILABLE"])
def test_transient_failure_has_bounded_retries_and_no_student_score(
    db_session, llm_job, llm_settings, category,
):
    _, _, run_id = llm_job
    provider = SequenceProvider(*[
        ProviderError(category, "Provider temporarily unavailable.", retryable=True)
        for _ in range(llm_settings.max_attempts)
    ])
    worker_for(db_session, llm_settings, provider).run_once()
    run = load_run(db_session, run_id)
    assert run.status == "FAILED"
    assert run.error_category == category
    assert len(provider.calls) == llm_settings.max_attempts
    assert run.attempt_count == len(provider.calls)
    assert run.llm_raw_score is None and run.llm_percentage is None
    assert run.validated_criterion_count == 0 and not run.results


def test_authentication_failure_is_not_retried(db_session, llm_job, llm_settings):
    _, _, run_id = llm_job
    provider = SequenceProvider(ProviderError("PROVIDER_AUTHENTICATION", "Provider authentication failed."))
    worker_for(db_session, llm_settings, provider).run_once()
    run = load_run(db_session, run_id)
    assert run.status == "FAILED" and run.error_category == "PROVIDER_AUTHENTICATION"
    assert len(provider.calls) == 1 and run.llm_raw_score is None


def test_transient_failure_can_recover(db_session, llm_job, llm_settings):
    _, rubric, run_id = llm_job
    provider = SequenceProvider(
        ProviderError("PROVIDER_RATE_LIMIT", "Provider rate limited.", retryable=True), response_for(rubric),
    )
    worker_for(db_session, llm_settings, provider).run_once()
    assert load_run(db_session, run_id).status == "COMPLETED"
    assert len(provider.calls) == 2


def test_rate_limit_waits_for_provider_cooldown(db_session, llm_job, llm_settings, monkeypatch):
    import app.llm_grading.worker as worker_module

    now = datetime.now(timezone.utc)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(worker_module, "datetime", Clock)
    _, rubric, run_id = llm_job
    provider = SequenceProvider(
        ProviderError("PROVIDER_RATE_LIMIT", "Provider rate limited.",
                      retryable=True, retry_after_seconds=45),
        response_for(rubric),
    )
    delays = []

    class Cancellation:
        def is_set(self):
            return False

        def wait(self, delay):
            delays.append(delay)
            return False

    worker = worker_for(db_session, llm_settings, provider)
    assert worker.claim_next() == run_id
    worker.process_run(run_id, cancel_event=Cancellation())
    assert delays == []
    run = load_run(db_session, run_id)
    assert run.status == "QUEUED" and run.attempt_count == 1
    assert run.failure_kind == "PROVIDER"
    assert not worker.run_once()
    now += timedelta(seconds=46)
    restarted = worker_for(db_session, llm_settings, provider)
    assert restarted.run_once()
    run = load_run(db_session, run_id)
    assert run.status == "COMPLETED" and run.attempt_count == 2
    assert run.attempts[0].error_category == "PROVIDER_RATE_LIMIT"
    assert run.attempts[1].outcome == "VALIDATED"
    assert run.error_category is None and run.failure_kind is None


def test_invalid_response_exhaustion_does_not_fabricate_results(db_session, llm_job, llm_settings):
    _, _, run_id = llm_job
    provider = SequenceProvider(*["not valid JSON" for _ in range(llm_settings.validation_attempts)])
    worker_for(db_session, llm_settings, provider).run_once()
    run = load_run(db_session, run_id)
    assert run.status == "FAILED" and run.error_category == "INVALID_RESPONSE"
    assert len(provider.calls) == llm_settings.validation_attempts
    assert run.llm_raw_score is None and not run.results


def test_invalid_response_can_be_replaced_by_valid_response(db_session, llm_job, llm_settings):
    _, rubric, run_id = llm_job
    provider = SequenceProvider("{}", response_for(rubric))
    worker_for(db_session, llm_settings, provider).run_once()
    assert load_run(db_session, run_id).status == "COMPLETED"
    assert len(provider.calls) == 2


def test_rubric_edit_and_delete_use_immutable_snapshot(db_session, llm_job, llm_settings):
    _, rubric, run_id = llm_job
    provider = SequenceProvider(response_for(rubric))
    old_id = rubric.id
    rubric.max_marks = Decimal("99.00")
    rubric.criterion = "Changed after enqueue"
    db_session.commit()
    db_session.delete(rubric)
    db_session.commit()
    worker_for(db_session, llm_settings, provider).run_once()
    run = load_run(db_session, run_id)
    assert run.status == "COMPLETED"
    assert run.results[0].criterion_id_snapshot == old_id
    assert run.results[0].name == "Readability"
    assert run.results[0].max_marks == Decimal("5.00")
    assert run.rubric_snapshot[0]["name"] == "Readability"


def test_source_edit_before_claim_never_reaches_provider(db_session, llm_job, llm_settings):
    records, _, run_id = llm_job
    records.submission.source_code = "int main(){return 3;}"
    db_session.commit()
    provider = SequenceProvider()
    worker_for(db_session, llm_settings, provider).run_once()
    run = load_run(db_session, run_id)
    assert run.status == "FAILED" and run.error_category == "SOURCE_CHANGED"
    assert not provider.calls and run.llm_raw_score is None


def test_source_edit_during_provider_discards_response(db_session, llm_job, llm_settings):
    records, rubric, run_id = llm_job
    identity = records.submission.id

    def change_source():
        with Session(db_session.get_bind()) as other:
            other.get(Submission, identity).source_code = "int main(){return 6;}"
            other.commit()

    provider = SequenceProvider(response_for(rubric), callback=change_source)
    worker_for(db_session, llm_settings, provider).run_once()
    run = load_run(db_session, run_id)
    assert run.status == "FAILED" and run.error_category == "SOURCE_CHANGED"
    assert run.llm_raw_score is None and not run.results


def test_second_worker_cannot_claim_an_already_claimed_run(db_session, llm_job, llm_settings):
    _, rubric, run_id = llm_job
    first = worker_for(db_session, llm_settings, SequenceProvider(response_for(rubric)))
    second_provider = SequenceProvider()
    second = worker_for(db_session, llm_settings, second_provider)
    assert first.claim_next() == run_id
    assert second.claim_next() is None
    first.process_run(run_id)
    assert load_run(db_session, run_id).status == "COMPLETED"
    assert not second_provider.calls


def test_stale_interrupted_worker_is_requeued_without_zero_score(db_session, llm_job, llm_settings):
    _, _, run_id = llm_job
    worker = worker_for(db_session, llm_settings, SequenceProvider())
    assert worker.claim_next() == run_id
    run = load_run(db_session, run_id)
    run.started_at = datetime.now(timezone.utc) - timedelta(seconds=llm_settings.stale_after_seconds + 10)
    db_session.commit()
    assert worker.recover_stale_runs() == 1
    run = load_run(db_session, run_id)
    assert run.status == "QUEUED" and run.error_category == "WORKER_INTERRUPTED"
    assert run.llm_raw_score is None and not run.results


def test_recent_running_job_is_not_recovered(db_session, llm_job, llm_settings):
    _, _, run_id = llm_job
    worker = worker_for(db_session, llm_settings, SequenceProvider())
    assert worker.claim_next() == run_id
    assert worker.recover_stale_runs() == 0
    assert load_run(db_session, run_id).status == "RUNNING"


def test_cancelled_job_has_no_score(db_session, llm_job, llm_settings):
    _, _, run_id = llm_job
    provider = SequenceProvider()
    worker = worker_for(db_session, llm_settings, provider)
    assert worker.claim_next() == run_id
    cancel_event = threading.Event()
    cancel_event.set()
    worker.process_run(run_id, cancel_event=cancel_event)
    run = load_run(db_session, run_id)
    assert run.status == "FAILED" and run.llm_raw_score is None
    assert not provider.calls


def test_failed_retry_preserves_successful_history(db_session, llm_job, llm_settings, users):
    from app.services.llm_grading_service import enqueue_llm_grading, get_llm_grading_run

    records, rubric, first_id = llm_job
    worker_for(db_session, llm_settings, SequenceProvider(response_for(rubric))).run_once()
    # A changed generation configuration creates a distinct grading identity.
    changed_settings = llm_settings.model_copy(update={"temperature": 0.5})
    second = enqueue_llm_grading(
        db_session, records.assignment.id, records.submission.id,
        actor=users["instructor"], settings=changed_settings,
    )
    second_id = second.id
    worker_for(db_session, llm_settings, SequenceProvider(
        ProviderError("PROVIDER_AUTHENTICATION", "Provider authentication failed."),
    )).run_once()
    first = get_llm_grading_run(
        db_session, records.assignment.id, records.submission.id, first_id, actor=users["instructor"],
    )
    assert first.status == "COMPLETED" and first.llm_raw_score == Decimal("3.50")
    assert load_run(db_session, second_id).status == "FAILED"


def test_database_failure_rolls_back_partial_evidence(db_session, llm_job, llm_settings):
    from app.models.llm_grading import LLMCriterionResult

    _, rubric, run_id = llm_job

    def unavailable(_mapper, _connection, _target):
        raise SQLAlchemyError("private-database-detail-that-must-not-be-persisted")

    event.listen(LLMCriterionResult, "before_insert", unavailable)
    try:
        worker_for(db_session, llm_settings, SequenceProvider(response_for(rubric))).run_once()
    finally:
        event.remove(LLMCriterionResult, "before_insert", unavailable)
    run = load_run(db_session, run_id)
    assert run.status == "FAILED" and run.error_category == "PERSISTENCE"
    assert run.llm_raw_score is None and not run.results
    assert "private-database" not in run.error_message


def test_recovered_worker_cannot_publish_late_result(db_session, llm_job, llm_settings):
    from app.models.llm_grading import LLMGradingRun

    _, rubric, run_id = llm_job
    recovery = worker_for(db_session, llm_settings, SequenceProvider())

    def expire_and_recover():
        with Session(db_session.get_bind()) as other:
            run = other.get(LLMGradingRun, run_id)
            run.started_at = datetime.now(timezone.utc) - timedelta(seconds=llm_settings.stale_after_seconds + 10)
            other.commit()
        assert recovery.recover_stale_runs() == 1

    first = worker_for(
        db_session, llm_settings,
        SequenceProvider(response_for(rubric), callback=expire_and_recover),
    )
    assert first.claim_next() == run_id
    first.process_run(run_id)
    run = load_run(db_session, run_id)
    assert run.status == "QUEUED" and run.error_category == "WORKER_INTERRUPTED"
    assert run.claim_token is None and run.llm_raw_score is None and not run.results


def test_worker_logs_and_errors_exclude_provider_exception_and_source(
    db_session, llm_job, llm_settings, caplog,
):
    _, _, run_id = llm_job
    caplog.set_level("INFO", logger="grading.llm")
    provider = SequenceProvider(RuntimeError("raw-private-provider-body-and-credential"))
    worker_for(db_session, llm_settings, provider).run_once()
    run = load_run(db_session, run_id)
    assert run.status == "FAILED" and run.error_category == "INTERNAL_ERROR"
    assert "raw-private-provider" not in run.error_message
    assert "raw-private-provider" not in caplog.text
    assert "objective-private-source-298345" not in caplog.text
    assert "test-only-secret" not in caplog.text
    assert str(run_id) in caplog.text
