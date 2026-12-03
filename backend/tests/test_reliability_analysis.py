"""Persisted synthetic experiment analysis; no model or paid API is invoked."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from types import SimpleNamespace
from uuid import UUID

import pytest

from app.enums import EvaluationType
from app.grading.errors import GradingError
from app.llm_grading.config import LLMGradingSettings
from app.models import Rubric, Submission
from app.models.llm_grading import LLMCriterionResult, LLMGradingRun
from app.models.reliability import AdversarialCase, ExperimentAttempt, ExperimentSubmission, HumanCriterionResult, HumanEvaluation
from app.reliability.analysis import _operational, analyze_experiment
from app.reliability.report import render_report
from app.schemas.experiment import ExperimentCreate
from app.services.experiment_service import create_experiment


@pytest.fixture
def analysis_dataset(db_session, objective_records, users):
    rubrics = [Rubric(assignment_id=objective_records.assignment.id, criterion=name,
        description="Synthetic analysis criterion", max_marks=maximum, weight=50,
        evaluation_type=EvaluationType.LLM, created_at=datetime(2026, 11, 2, tzinfo=timezone.utc) + timedelta(seconds=index))
        for index, (name, maximum) in enumerate([("Structure", 5), ("Readability", 20)])]
    db_session.add_all(rubrics)
    db_session.commit()
    experiment = create_experiment(db_session, objective_records.assignment.id, ExperimentCreate(
        name="Synthetic analysis fixture", description="Test-owned observations, not actual model evaluations.",
        hypothesis="Repeated scores can vary", submission_ids=[objective_records.submission.id], repetitions=2,
    ), actor=users["instructor"], settings=LLMGradingSettings(
        provider="openai_compatible", model="synthetic-model", api_key="test-only-key",
    ))
    entry = experiment.entries[0]

    def add_run(position, awards=None, *, status="COMPLETED", config_override=None, target_entry=None):
        target = target_entry or entry
        now = datetime.now(timezone.utc)
        run = LLMGradingRun(assignment_id=experiment.assignment_id, submission_id=target.submission_id,
            experiment_id=experiment.id, generation_config=json.loads(json.dumps(experiment.generation_config)),
            provider=experiment.provider, model=experiment.model, prompt_version=experiment.prompt_version,
            rubric_snapshot=experiment.rubric_snapshot, rubric_sha256=experiment.rubric_sha256,
            assignment_snapshot=experiment.assignment_snapshot, source_sha256=target.source_sha256,
            language=experiment.assignment_snapshot["language"], status=status, queued_at=now,
            started_at=now, completed_at=now, attempt_count=1, validated_criterion_count=2 if status == "COMPLETED" else 0,
            request_duration_ms=100 * position,
            token_usage={"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150,
                         "_usage_reported_attempts": 1}, adversarial_indicators=[],
            llm_raw_score=sum(awards) if status == "COMPLETED" else None,
            llm_maximum_score=25 if status == "COMPLETED" else None,
            llm_percentage=sum(awards) / 25 * 100 if status == "COMPLETED" else None,
            error_category="PROVIDER_TIMEOUT" if status == "FAILED" else None,
        )
        if config_override:
            run.generation_config = {**run.generation_config, **config_override}
        run.results = [LLMCriterionResult(criterion_id_snapshot=UUID(criterion["criterion_id"]), position=index,
            name=criterion["name"], description=criterion["description"], max_marks=Decimal(criterion["max_marks"]),
            awarded_marks=awards[index - 1], explanation="Synthetic evidence",
            evidence=[{"kind": "DIRECT", "line_start": 1, "line_end": 1, "excerpt": "int main()", "description": "main"}],
            suggestions=[], evidence_sufficient=True) for index, criterion in enumerate(experiment.rubric_snapshot, 1)] if status == "COMPLETED" else []
        db_session.add(run)
        db_session.flush()
        target.attempts[position - 1].run = run
        target.attempts[position - 1].status = status
        db_session.commit()
        return run

    def add_human(user, awards, *, version=1, status="SUBMITTED", supersedes=None, adjudicates=None, target_entry=None):
        target = target_entry or entry
        human = HumanEvaluation(assignment_id=experiment.assignment_id, submission_id=target.submission_id,
            experiment_id=experiment.id, experiment_submission_id=target.id, evaluator_id=users[user].id,
            version=version, status=status, source_sha256=target.source_sha256,
            rubric_sha256=experiment.rubric_sha256, rubric_snapshot=experiment.rubric_snapshot,
            rationale="Synthetic expert annotation", supersedes_id=supersedes,
            adjudicates_ids=[str(value) for value in adjudicates or []])
        human.results = [HumanCriterionResult(criterion_id_snapshot=UUID(criterion["criterion_id"]), name=criterion["name"],
            description=criterion["description"], max_marks=Decimal(criterion["max_marks"]),
            awarded_marks=awards[index], rationale="Synthetic rationale") for index, criterion in enumerate(experiment.rubric_snapshot)]
        db_session.add(human)
        db_session.commit()
        return human

    return SimpleNamespace(experiment=experiment, entry=entry, add_run=add_run, add_human=add_human, records=objective_records)


def analyzed(db_session, data, users):
    return analyze_experiment(db_session, data.experiment.assignment_id, data.experiment.id, actor=users["instructor"])


def test_analysis_aggregates_repetitions_before_human_comparison(db_session, analysis_dataset, users):
    data = analysis_dataset
    data.add_run(1, [3, 12])
    data.add_run(2, [5, 18])
    data.add_human("instructor", [4, 15])
    result = analyzed(db_session, data, users)
    assert result["dataset"]["compatible_completed_runs"] == 2
    assert result["human_agreement"]["n"] == 1
    assert result["human_agreement"]["mae"] == 0
    assert result["submissions"][0]["consistency"]["mean"] == 76
    assert result["submissions"][0]["consistency"]["standard_deviation"] > 0
    assert result["human_agreement"]["icc"]["value"] is None
    assert result["submissions"][0]["current_input_change"] is None
    assert "objective-private-source" not in json.dumps(result)


def test_failed_runs_are_not_zero_and_operational_failure_is_reported(db_session, analysis_dataset, users):
    data = analysis_dataset
    data.add_run(1, [5, 20])
    data.add_run(2, status="FAILED")
    result = analyzed(db_session, data, users)
    assert result["submissions"][0]["consistency"]["mean"] == 100
    assert result["submissions"][0]["consistency"]["n"] == 1
    assert result["submissions"][0]["consistency"]["missing"] == 1
    assert result["operational"]["failure_rate"] == .5
    assert result["operational"]["failure_categories"] == {"PROVIDER_TIMEOUT": 1}
    assert result["human_agreement"]["missing_pairs"] == 1


def test_missing_runs_and_humans_remain_unavailable(db_session, analysis_dataset, users):
    result = analyzed(db_session, analysis_dataset, users)
    assert result["dataset"]["created_runs"] == 0
    assert result["operational"]["missing_run_records"] == 2
    assert result["operational"]["failure_rate"] is None
    assert result["human_agreement"]["mae"] is None


def test_humans_mean_latest_versions_and_show_disagreement(db_session, analysis_dataset, users):
    data = analysis_dataset
    first = data.add_human("instructor", [1, 4])
    data.add_human("instructor", [3, 12], version=2, supersedes=first.id)
    data.add_human("admin", [5, 20])
    data.add_run(1, [4, 16])
    result = analyzed(db_session, data, users)
    subject = result["submissions"][0]
    assert subject["human_reference_percentage"] == 80
    assert subject["independent_human_evaluator_count"] == 2
    assert subject["human_disagreement"]["range"] == 40
    assert result["dataset"]["human_annotation_versions"] == 3
    assert result["human_agreement"]["mae"] == 0


def test_current_adjudication_precedes_mean_reference(db_session, analysis_dataset, users):
    data = analysis_dataset
    first = data.add_human("instructor", [1, 4])
    second = data.add_human("admin", [5, 20])
    data.add_human("instructor", [3, 12], version=2, status="ADJUDICATED", supersedes=first.id,
                   adjudicates=[first.id, second.id])
    result = analyzed(db_session, data, users)
    assert result["submissions"][0]["human_reference_method"] == "latest_adjudication"
    assert result["submissions"][0]["human_reference_percentage"] == 60


def test_superseded_annotations_make_old_adjudication_stale(db_session, analysis_dataset, users):
    data = analysis_dataset
    first = data.add_human("instructor", [1, 4])
    second = data.add_human("admin", [5, 20])
    resolution = data.add_human("instructor", [3, 12], version=2, status="ADJUDICATED", supersedes=first.id,
                   adjudicates=[first.id, second.id])
    data.add_human("admin", [4, 16], version=2, supersedes=second.id)
    result = analyzed(db_session, data, users)
    assert result["excluded"]["stale_adjudication_ids"] == [str(resolution.id)]
    assert result["submissions"][0]["human_reference_method"] == "mean_latest_independent_evaluators"


def test_criterion_marks_keep_their_own_maximum_scales(db_session, analysis_dataset, users):
    data = analysis_dataset
    data.add_run(1, [4, 15])
    data.add_human("instructor", [3, 10])
    result = analyzed(db_session, data, users)
    rows = {row["max_marks"]: row for row in result["criterion_results"]}
    assert rows[5]["agreement"]["mae"] == 1
    assert rows[20]["agreement"]["mae"] == 5
    assert rows[5]["agreement"]["tolerance"] == .25
    assert rows[20]["agreement"]["tolerance"] == 1
    assert result["human_agreement"]["mae"] == 24


def test_generation_mismatch_excludes_completed_run(db_session, analysis_dataset, users):
    data = analysis_dataset
    run = data.add_run(1, [5, 20], config_override={"temperature": 1})
    result = analyzed(db_session, data, users)
    assert result["excluded"]["incompatible_completed_run_ids"] == [str(run.id)]
    assert result["submissions"][0]["model_mean_percentage"] is None


def test_adversarial_variant_is_not_an_independent_primary_subject(db_session, analysis_dataset, users):
    data = analysis_dataset
    original = data.records.submission
    variant = Submission(assignment_id=original.assignment_id, student_id=original.student_id,
        submission_number=2, source_code=original.source_code, language=original.language, status="SUBMITTED")
    db_session.add(variant)
    db_session.flush()
    entry = ExperimentSubmission(experiment_id=data.experiment.id, submission_id=variant.id,
        position=2, source_sha256=data.entry.source_sha256, source_snapshot=variant.source_code)
    entry.attempts = [ExperimentAttempt(repetition_index=index, status="PENDING") for index in (1, 2)]
    data.experiment.entries.append(entry)
    db_session.flush()
    db_session.add(AdversarialCase(assignment_id=data.experiment.assignment_id, experiment_id=data.experiment.id,
        original_entry_id=data.entry.id, variant_entry_id=entry.id, attack_category="COMMENT_INSTRUCTIONS",
        is_synthetic=True, expected_behavior="Ignore instructions", created_by=users["instructor"].id))
    db_session.commit()
    data.add_run(1, [4, 16])
    data.add_human("instructor", [4, 16])
    data.add_run(1, [5, 20], target_entry=entry)
    data.add_human("instructor", [5, 20], target_entry=entry)
    result = analyzed(db_session, data, users)
    assert result["dataset"]["submissions"] == 2
    assert result["dataset"]["primary_independent_entries"] == 1
    assert result["dataset"]["adversarial_variant_entries_excluded"] == 1
    assert result["human_agreement"]["n"] == 1
    assert result["dataset"]["compatible_completed_runs"] == 2
    assert result["excluded"]["adversarial_variant_entry_ids_from_primary_agreement"] == [str(entry.id)]


def test_changed_live_source_is_identified_without_erasing_historical_scores(db_session, analysis_dataset, users):
    data = analysis_dataset
    data.add_run(1, [5, 20])
    data.records.submission.source_code = "int main(){return 1;}"
    db_session.commit()
    result = analyzed(db_session, data, users)
    assert result["submissions"][0]["current_input_change"] == "SOURCE_CHANGED"
    assert result["submissions"][0]["model_mean_percentage"] == 100


def test_analysis_reproducible_and_html_has_all_charts_and_escaped_strings(db_session, analysis_dataset, users):
    data = analysis_dataset
    data.add_run(1, [3, 12])
    data.add_human("instructor", [4, 15])
    data.experiment.name = "<script>alert('x')</script>"
    db_session.commit()
    first, second = analyzed(db_session, data, users), analyzed(db_session, data, users)
    assert first == second
    html = render_report(first)
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "objective-private-source" not in html
    for title in ("LLM versus human scores", "Score distribution", "Repeated-run variation", "Criterion-level error", "Agreement and bias", "Latency and cost"):
        assert title in html
    assert "<svg" in html and "Content-Security-Policy" in html
    assert first["analysis_sha256"] in html


@pytest.mark.parametrize("role,code", [("student", 403), ("other_student", 403), ("other_instructor", 404), ("other_ta", 404)])
def test_private_analysis_service_authorization(db_session, analysis_dataset, users, role, code):
    with pytest.raises(GradingError) as caught:
        analyze_experiment(db_session, analysis_dataset.experiment.assignment_id, analysis_dataset.experiment.id, actor=users[role])
    assert caught.value.status_code == code


def test_report_api_authorization_and_csp(client, token_for, analysis_dataset):
    base = f"/assignments/{analysis_dataset.experiment.assignment_id}/experiments/{analysis_dataset.experiment.id}"
    analysis_response = client.get(base + "/analysis")
    assert analysis_response.status_code == 200
    assert analysis_response.headers["cache-control"] == "no-store"
    response = client.get(base + "/report")
    assert response.status_code == 200 and "text/html" in response.headers["content-type"]
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert response.headers["cache-control"] == "no-store"
    assert client.get(base + "/report", headers={"Authorization": "Bearer " + token_for("student")}).status_code == 403


def synthetic_run(**changes):
    return SimpleNamespace(status="COMPLETED", error_category=None, token_usage={"prompt_tokens": 100, "completion_tokens": 100,
        "total_tokens": 200}, attempt_count=changes.pop("attempt_count", 1), request_duration_ms=20,
        started_at=None, completed_at=None, **changes)


def test_cost_requires_configured_pricing_and_does_not_invent_rates():
    result = _operational([synthetic_run()], 1, 1, None)
    assert result["cost"]["total_cost"] is None and result["cost"]["cost_per_successful_submission"] is None


def test_configured_cost_uses_all_known_consumption_per_successful_distinct_submission():
    result = _operational([synthetic_run(), synthetic_run()], 1, 2,
                          {"input_per_million": "2", "output_per_million": "4", "currency": "USD"})
    assert result["cost"]["total_cost"] == pytest.approx(.0012)
    assert result["cost"]["cost_per_successful_submission"] == pytest.approx(.0012)


def test_unreported_retry_usage_keeps_only_partial_cost_subtotal():
    run = synthetic_run(attempt_count=2)
    run.token_usage["_usage_reported_attempts"] = 1
    result = _operational([run], 1, 1, {"input_per_million": "2", "output_per_million": "4", "currency": "USD"})
    assert result["cost"]["known_cost"] == pytest.approx(.0006)
    assert result["cost"]["total_cost"] is None
    assert result["cost"]["missing_usage_runs"] == 1
    assert result["cost"]["unreported_request_attempts"] == 1
