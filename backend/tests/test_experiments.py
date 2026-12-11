"""Controlled repetition tests use synthetic sources and mocked providers only."""

from decimal import Decimal
from datetime import datetime, timedelta, timezone
import hashlib
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.enums import EvaluationType
from app.grading.errors import GradingError
from app.llm_grading.config import LLMGradingSettings, get_llm_grading_settings
from app.llm_grading.errors import ProviderError
from app.llm_grading.provider import ProviderResponse
from app.llm_grading.worker import LLMGradingWorker
from app.models import AssignmentTAMembership, Rubric, Submission
from app.models.llm_grading import LLMGradingRun
from app.models.reliability import ExperimentAttempt, GradingExperiment
from app.reliability.control import advance_experiments, check_experiment_run, input_change_category
from app.schemas.experiment import ExperimentCreate
from app.services.experiment_service import (
    cancel_experiment, create_experiment, get_experiment, start_experiment,
)


@pytest.fixture
def experiment_settings():
    return LLMGradingSettings(provider="openai_compatible", model="synthetic-test-model",
                              api_key="test-only-experiment-credential", retry_base_seconds=0,
                              temperature=0)


@pytest.fixture
def experiment_dataset(db_session, objective_records, users):
    rubric = Rubric(assignment_id=objective_records.assignment.id, criterion="Structure",
                    description="Use understandable implementation structure.",
                    max_marks=Decimal("10"), weight=Decimal("100"), evaluation_type=EvaluationType.LLM)
    db_session.add(rubric)
    db_session.add(AssignmentTAMembership(assignment_id=objective_records.assignment.id,
                   ta_id=users["ta"].id, granted_by=users["instructor"].id))
    db_session.commit()
    return SimpleNamespace(records=objective_records, rubric=rubric)


def configuration(dataset, **kwargs):
    return ExperimentCreate(name="Synthetic reliability pilot", hypothesis="Repeated marks are stable.",
                            submission_ids=[dataset.records.submission.id], **kwargs)


def create(db_session, dataset, users, settings, **kwargs):
    return create_experiment(db_session, dataset.records.assignment.id, configuration(dataset, **kwargs),
                             actor=users["instructor"], settings=settings)


class Provider:
    def __init__(self, rubric_id, outcomes=None):
        self.rubric_id = rubric_id
        self.outcomes = list(outcomes or [])
        self.calls = []

    def generate(self, messages, *, schema):
        self.calls.append(messages)
        result = self.outcomes.pop(0) if self.outcomes else 8
        if isinstance(result, Exception):
            raise result
        return ProviderResponse(json.dumps({"criteria": [{
            "criterion_id": str(self.rubric_id), "awarded_marks": result, "max_marks": 10,
            "explanation": "The structure is directly observable in the small submitted implementation.",
            "evidence": [{"kind": "DIRECT", "line_start": 1, "line_end": 1,
                          "excerpt": "int main()", "description": "A main function is present."}],
            "suggestions": [], "evidence_sufficient": True,
        }]}), request_id="synthetic-request", usage={"prompt_tokens": 10, "completion_tokens": 10})


def worker(db_session, settings, provider):
    return LLMGradingWorker(settings, session_factory=sessionmaker(bind=db_session.get_bind(),
                            expire_on_commit=False), provider=provider)


def test_default_pilot_snapshots_inputs_and_all_generation_configuration(
    db_session, experiment_dataset, users, experiment_settings,
):
    exp = create(db_session, experiment_dataset, users, experiment_settings)
    assert exp.status == "DRAFT" and exp.repetitions == 5
    assert len(exp.entries[0].attempts) == 5
    assert exp.entries[0].source_snapshot == experiment_dataset.records.submission.source_code
    assert exp.entries[0].source_sha256 == hashlib.sha256(exp.entries[0].source_snapshot.encode()).hexdigest()
    assert exp.generation_config["temperature"] == 0
    assert exp.generation_config["max_output_tokens"] == 4096
    assert exp.generation_config["max_attempts"] == 3
    assert exp.generation_config["validation_attempts"] == 2
    assert exp.generation_config["provider"] == exp.provider
    assert "api_key" not in exp.generation_config
    assert "test-only-experiment-credential" not in json.dumps(exp.generation_config)
    assert not list(db_session.scalars(select(LLMGradingRun)))


def test_five_repetitions_preserve_distinct_completed_run_uuids(
    db_session, experiment_dataset, users, experiment_settings,
):
    exp = create(db_session, experiment_dataset, users, experiment_settings)
    start_experiment(db_session, exp.assignment_id, exp.id, actor=users["instructor"])
    provider = Provider(experiment_dataset.rubric.id, [2, 4, 6, 8, 10])
    consumer = worker(db_session, experiment_settings, provider)
    for _ in range(5):
        assert consumer.run_once()
    assert not consumer.run_once()
    exp = get_experiment(db_session, exp.assignment_id, exp.id, actor=users["instructor"])
    attempts = exp.entries[0].attempts
    assert exp.status == "COMPLETED"
    assert len({attempt.run_id for attempt in attempts}) == 5
    assert all(attempt.status == "COMPLETED" for attempt in attempts)
    assert [attempt.run.llm_raw_score for attempt in attempts] == [2, 4, 6, 8, 10]
    assert all(attempt.run.generation_config == exp.generation_config for attempt in attempts)
    assert all(attempt.run.rubric_snapshot == exp.rubric_snapshot for attempt in attempts)
    assert len(provider.calls) == 5
    assert experiment_dataset.records.submission.status == "SUBMITTED"


def test_duplicate_start_cannot_create_duplicate_attempts(db_session, experiment_dataset, users, experiment_settings):
    exp = create(db_session, experiment_dataset, users, experiment_settings)
    start_experiment(db_session, exp.assignment_id, exp.id, actor=users["instructor"])
    with pytest.raises(GradingError) as conflict:
        start_experiment(db_session, exp.assignment_id, exp.id, actor=users["instructor"])
    assert conflict.value.status_code == 409
    assert len(list(db_session.scalars(select(ExperimentAttempt)))) == 5
    assert len(list(db_session.scalars(select(LLMGradingRun)))) == 1


def test_rate_limited_repetition_resumes_before_next_repetition(
    db_session, experiment_dataset, users, experiment_settings,
):
    from app.models.llm_grading import LLMProviderQuota

    exp = create(db_session, experiment_dataset, users, experiment_settings, repetitions=2)
    start_experiment(db_session, exp.assignment_id, exp.id, actor=users["instructor"])
    provider = Provider(experiment_dataset.rubric.id, [
        ProviderError("PROVIDER_RATE_LIMIT", "limited", True, 120, http_status=429), 8, 8,
    ])
    assert worker(db_session, experiment_settings, provider).run_once()
    exp = get_experiment(db_session, exp.assignment_id, exp.id, actor=users["instructor"])
    first_id = exp.entries[0].attempts[0].run_id
    assert exp.status == "RUNNING" and exp.entries[0].attempts[0].status == "ENQUEUED"
    assert exp.entries[0].attempts[1].status == "PENDING"
    assert not worker(db_session, experiment_settings, provider).run_once()
    run = db_session.get(LLMGradingRun, first_id)
    run.next_attempt_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.scalar(select(LLMProviderQuota)).blocked_until = run.next_attempt_at
    db_session.commit()
    assert worker(db_session, experiment_settings, provider).run_once()
    assert worker(db_session, experiment_settings, provider).run_once()
    exp = get_experiment(db_session, exp.assignment_id, exp.id, actor=users["instructor"])
    assert exp.status == "COMPLETED"
    assert exp.entries[0].attempts[0].run_id == first_id
    assert len({attempt.run_id for attempt in exp.entries[0].attempts}) == 2
    assert len(provider.calls) == 3


def test_blocked_first_page_does_not_starve_later_experiments(
    db_session, experiment_dataset, users, experiment_settings,
):
    first = create(db_session, experiment_dataset, users, experiment_settings, repetitions=1)
    start_experiment(db_session, first.assignment_id, first.id, actor=users["instructor"])
    baseline = datetime.now(timezone.utc)
    first.created_at = baseline
    db_session.commit()
    # These experiments all wait for the first submission's active run.
    for index in range(1, 50):
        blocked = create(db_session, experiment_dataset, users, experiment_settings, repetitions=1)
        blocked.status = "RUNNING"
        blocked.created_at = baseline + timedelta(seconds=index)
        db_session.commit()
    original = experiment_dataset.records.submission
    other = Submission(assignment_id=first.assignment_id, student_id=original.student_id,
                       submission_number=2, source_code=original.source_code, language=original.language)
    db_session.add(other)
    db_session.commit()
    later = create_experiment(db_session, first.assignment_id,
        ExperimentCreate(name="Later runnable experiment", hypothesis="Runnable jobs are not starved.",
                         submission_ids=[other.id], repetitions=1),
        actor=users["instructor"], settings=experiment_settings)
    later.status = "RUNNING"
    later.created_at = baseline + timedelta(seconds=50)
    db_session.commit()
    assert advance_experiments(db_session) == 1
    later = get_experiment(db_session, later.assignment_id, later.id, actor=users["instructor"])
    assert later.entries[0].attempts[0].status == "ENQUEUED"
    assert len(list(db_session.scalars(select(LLMGradingRun)))) == 2


def test_failed_provider_attempt_preserved_without_zero_result(db_session, experiment_dataset, users, experiment_settings):
    exp = create(db_session, experiment_dataset, users, experiment_settings, repetitions=2)
    start_experiment(db_session, exp.assignment_id, exp.id, actor=users["instructor"])
    provider = Provider(experiment_dataset.rubric.id, [
        ProviderError("PROVIDER_AUTHENTICATION", "Synthetic failure"), 7,
    ])
    consumer = worker(db_session, experiment_settings, provider)
    assert consumer.run_once() and consumer.run_once()
    exp = get_experiment(db_session, exp.assignment_id, exp.id, actor=users["instructor"])
    assert exp.status == "COMPLETED_WITH_FAILURES"
    first, second = exp.entries[0].attempts
    assert first.run.status == "FAILED" and first.run.llm_raw_score is None and not first.run.results
    assert second.run.llm_raw_score == 7 and first.run_id != second.run_id


@pytest.mark.parametrize("change,category", [("source", "SOURCE_CHANGED"), ("rubric", "RUBRIC_CHANGED"),
                                            ("assignment", "ASSIGNMENT_CHANGED")])
def test_input_drift_preserves_failed_runs_and_never_calls_provider(
    db_session, experiment_dataset, users, experiment_settings, change, category,
):
    exp = create(db_session, experiment_dataset, users, experiment_settings, repetitions=2)
    if change == "source":
        experiment_dataset.records.submission.source_code = "int main(){return 9;}"
    elif change == "rubric":
        experiment_dataset.rubric.max_marks = 9
    else:
        experiment_dataset.records.assignment.description = "Changed assignment context"
    db_session.commit()
    assert input_change_category(db_session, exp, exp.entries[0]) == category
    start_experiment(db_session, exp.assignment_id, exp.id, actor=users["instructor"])
    provider = Provider(experiment_dataset.rubric.id)
    consumer = worker(db_session, experiment_settings, provider)
    consumer.run_once()
    exp = get_experiment(db_session, exp.assignment_id, exp.id, actor=users["instructor"])
    assert exp.status == "COMPLETED_WITH_FAILURES"
    assert len({attempt.run_id for attempt in exp.entries[0].attempts}) == 2
    assert all(attempt.run.error_category == category for attempt in exp.entries[0].attempts)
    assert all(attempt.run.llm_raw_score is None for attempt in exp.entries[0].attempts)
    assert not provider.calls


def test_existing_active_run_serializes_another_experiment(db_session, experiment_dataset, users, experiment_settings):
    first = create(db_session, experiment_dataset, users, experiment_settings, repetitions=1)
    second = create(db_session, experiment_dataset, users, experiment_settings, repetitions=1)
    start_experiment(db_session, first.assignment_id, first.id, actor=users["instructor"])
    second = start_experiment(db_session, second.assignment_id, second.id, actor=users["instructor"])
    assert second.entries[0].attempts[0].run_id is None
    assert len(list(db_session.scalars(select(LLMGradingRun)))) == 1
    consumer = worker(db_session, experiment_settings, Provider(experiment_dataset.rubric.id))
    assert consumer.run_once() and consumer.run_once()
    assert get_experiment(db_session, first.assignment_id, first.id, actor=users["instructor"]).status == "COMPLETED"
    assert get_experiment(db_session, second.assignment_id, second.id, actor=users["instructor"]).status == "COMPLETED"


def test_cancellation_fences_running_worker_and_cancels_planned_slots(
    db_session, experiment_dataset, users, experiment_settings,
):
    exp = create(db_session, experiment_dataset, users, experiment_settings)
    start_experiment(db_session, exp.assignment_id, exp.id, actor=users["instructor"])
    provider = Provider(experiment_dataset.rubric.id)
    consumer = worker(db_session, experiment_settings, provider)
    run_id = consumer.claim_next()
    exp = cancel_experiment(db_session, exp.assignment_id, exp.id, actor=users["instructor"])
    consumer.process_run(run_id)
    run = db_session.get(LLMGradingRun, run_id, populate_existing=True)
    assert exp.status == "CANCELLED" and all(item.status == "CANCELLED" for item in exp.entries[0].attempts)
    assert run.status == "FAILED" and run.error_category == "EXPERIMENT_CANCELLED"
    assert run.llm_raw_score is None and not provider.calls
    assert advance_experiments(db_session) == 0


@pytest.mark.parametrize("role,expected", [("instructor", None), ("admin", None), ("ta", None),
                                          ("student", 403), ("other_instructor", 404), ("other_ta", 404)])
def test_assignment_permissions_in_service(db_session, experiment_dataset, users, experiment_settings, role, expected):
    exp = create(db_session, experiment_dataset, users, experiment_settings)
    if expected:
        with pytest.raises(GradingError) as denied:
            get_experiment(db_session, exp.assignment_id, exp.id, actor=users[role])
        assert denied.value.status_code == expected
    else:
        assert get_experiment(db_session, exp.assignment_id, exp.id, actor=users[role]).id == exp.id


def test_generation_overrides_are_frozen_but_endpoint_and_model_cannot_be_supplied(
    db_session, experiment_dataset, users, experiment_settings,
):
    from pydantic import ValidationError
    exp = create(db_session, experiment_dataset, users, experiment_settings,
                 generation_settings={"temperature": 0.5, "max_output_tokens": 2048})
    assert exp.generation_config["temperature"] == 0.5 and exp.generation_config["max_output_tokens"] == 2048
    with pytest.raises(ValidationError):
        configuration(experiment_dataset, generation_settings={"base_url": "https://malicious.test"})
    with pytest.raises(ValidationError):
        configuration(experiment_dataset, model="invented-model")


def test_dataset_selection_is_scoped_and_duplicate_ids_rejected(db_session, experiment_dataset, users, experiment_settings):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        ExperimentCreate(name="Duplicate", hypothesis="Test", submission_ids=[
            experiment_dataset.records.submission.id, experiment_dataset.records.submission.id,
        ])
    with pytest.raises(GradingError) as missing:
        create_experiment(db_session, experiment_dataset.records.assignment.id,
                          ExperimentCreate(name="Missing", hypothesis="Test", submission_ids=[uuid4()]),
                          actor=users["instructor"], settings=experiment_settings)
    assert missing.value.status_code == 404


def test_attempt_uniqueness_is_database_enforced(db_session, experiment_dataset, users, experiment_settings):
    exp = create(db_session, experiment_dataset, users, experiment_settings)
    entry = exp.entries[0]
    db_session.add(ExperimentAttempt(experiment_submission_id=entry.id, repetition_index=1, status="PENDING"))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_aggregate_experiment_budget_rejects_an_excessive_plan_before_loading_sources(
    db_session, experiment_dataset, users, experiment_settings,
):
    data = ExperimentCreate(name="Excessive", hypothesis="Synthetic limit test",
                            submission_ids=[uuid4() for _ in range(21)], repetitions=50)
    with pytest.raises(GradingError) as excessive:
        create_experiment(db_session, experiment_dataset.records.assignment.id, data,
                          actor=users["instructor"], settings=experiment_settings)
    assert excessive.value.status_code == 422 and "1000" in excessive.value.detail
    assert not list(db_session.scalars(select(GradingExperiment)))


def test_experiment_api_accepts_configuration_and_protects_results(
    client, db_session, experiment_dataset, users, experiment_settings, token_for,
):
    from app.main import app
    app.dependency_overrides[get_llm_grading_settings] = lambda: experiment_settings
    base = f"/assignments/{experiment_dataset.records.assignment.id}/experiments"
    response = client.post(base, json=configuration(experiment_dataset).model_dump(mode="json", exclude_unset=True))
    assert response.status_code == 201, response.text
    body = response.json()
    assert "source_snapshot" not in response.text and "test-only-experiment-credential" not in response.text
    assert client.post(base + "/" + body["id"] + "/start").status_code == 202
    assert client.get(base + "/" + body["id"] + "/results").status_code == 200
    headers = {"Authorization": "Bearer " + token_for("student")}
    assert client.get(base + "/" + body["id"], headers=headers).status_code == 403
    assert client.get(base + "/" + body["id"] + "/results", headers=headers).status_code == 403
    assert client.post(base + "/" + body["id"] + "/cancel").status_code == 200
