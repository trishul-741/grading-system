"""Read-only, snapshot-checked adapter from experiment audit data to metrics."""

from collections import Counter
from datetime import timezone
from decimal import Decimal
import hashlib
import json
import statistics
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.grading.errors import GradingError
from app.models.reliability import HumanEvaluation
from app.reliability.metrics import agreement, repeated_consistency


ANALYSIS_VERSION = "reliability-v1"


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False, default=str).encode()).hexdigest()


def _scores(results, rubric):
    expected = {item["criterion_id"]: Decimal(item["max_marks"]) for item in rubric}
    rows = {str(row.criterion_id_snapshot): row for row in results}
    if len(rows) != len(results) or set(rows) != set(expected):
        return None
    scores = {}
    for identity, maximum in expected.items():
        row = rows[identity]
        award = Decimal(row.awarded_marks)
        if (not award.is_finite() or Decimal(row.max_marks) != maximum
                or not Decimal("0") <= award <= maximum):
            return None
        scores[identity] = float(award)
    return scores


def _run_scores(run, experiment, entry):
    if (run.status != "COMPLETED" or run.experiment_id != experiment.id
            or run.submission_id != entry.submission_id or run.assignment_id != experiment.assignment_id
            or run.source_sha256 != entry.source_sha256
            or run.rubric_sha256 != experiment.rubric_sha256
            or run.rubric_snapshot != experiment.rubric_snapshot
            or run.assignment_snapshot != experiment.assignment_snapshot
            or run.provider != experiment.provider or run.model != experiment.model
            or run.prompt_version != experiment.prompt_version
            or run.generation_config != experiment.generation_config):
        return None
    scores = _scores(run.results, experiment.rubric_snapshot)
    if scores is None or run.validated_criterion_count != len(scores):
        return None
    # Criterion records are the source of truth even if a stored total is altered.
    raw, maximum = sum(scores.values()), sum(float(item["max_marks"]) for item in experiment.rubric_snapshot)
    if maximum <= 0:
        return None
    return scores, raw / maximum * 100


def validated_run_scores(run, experiment, entry):
    """Shared trusted score projection for primary and adversarial analysis."""
    return _run_scores(run, experiment, entry)


def _human_scores(annotation, experiment, entry):
    if (annotation.experiment_submission_id != entry.id
            or annotation.experiment_id != experiment.id or annotation.assignment_id != experiment.assignment_id
            or annotation.submission_id != entry.submission_id
            or annotation.source_sha256 != entry.source_sha256
            or annotation.rubric_sha256 != experiment.rubric_sha256
            or annotation.rubric_snapshot != experiment.rubric_snapshot):
        return None
    return _scores(annotation.results, experiment.rubric_snapshot)


def _timestamp(value):
    if value is None:
        return None
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def _latencies(runs):
    request = [run.request_duration_ms for run in runs if run.request_duration_ms is not None]
    wall = []
    for run in runs:
        start, end = _timestamp(run.started_at), _timestamp(run.completed_at)
        attempts = getattr(run, "attempts", [])
        if attempts:
            start = min(_timestamp(attempt.started_at) for attempt in attempts)
        if start is not None and end is not None and end >= start:
            wall.append((end - start).total_seconds() * 1000)
    return {
        "provider_request_ms": {"n": len(request), "missing": len(runs) - len(request),
            "mean": statistics.mean(request) if request else None,
            "median": statistics.median(request) if request else None},
        "worker_wall_ms": {"n": len(wall), "missing": len(runs) - len(wall),
            "mean": statistics.mean(wall) if wall else None,
            "median": statistics.median(wall) if wall else None},
    }


def _operational(runs, successful_submissions, planned, pricing):
    counts = Counter(run.status for run in runs)
    terminal = counts["COMPLETED"] + counts["FAILED"]
    tokens = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    missing = {key: 0 for key in tokens}
    known_cost = Decimal("0")
    cost_missing = 0
    unreported_attempts = 0
    for run in runs:
        usage = run.token_usage or {}
        input_count = usage.get("prompt_tokens", usage.get("input_tokens"))
        output_count = usage.get("completion_tokens", usage.get("output_tokens"))
        total_count = usage.get("total_tokens")
        if total_count is None and type(input_count) is int and type(output_count) is int:
            total_count = input_count + output_count
        values = {"input_tokens": input_count, "output_tokens": output_count, "total_tokens": total_count}
        for name, value in values.items():
            if type(value) is int and value >= 0:
                tokens[name] += value
            else:
                missing[name] += 1
        # A preflight failure made no provider request; its known consumption is
        # zero. A request failure with unreported usage has unknown consumption.
        made_request = run.attempt_count > 0
        has_counts = type(input_count) is int and input_count >= 0 and type(output_count) is int and output_count >= 0
        reported_attempts = usage.get("_usage_reported_attempts")
        if type(reported_attempts) is not int or not 0 <= reported_attempts <= run.attempt_count:
            # Previous worker versions did not track request-level completeness.
            # A multi-request aggregate cannot establish every request's usage.
            reported_attempts = 1 if run.attempt_count == 1 and has_counts else 0
        if made_request and (reported_attempts != run.attempt_count or not has_counts):
            cost_missing += 1
            unreported_attempts += max(1, run.attempt_count - reported_attempts)
        if pricing is not None and made_request and has_counts:
            known_cost += (Decimal(input_count) * Decimal(str(pricing["input_per_million"]))
                           + Decimal(output_count) * Decimal(str(pricing["output_per_million"]))) / Decimal(1_000_000)
    cost_available = pricing is not None and cost_missing == 0
    return {
        "planned_attempts": planned, "created_runs": len(runs), "missing_run_records": max(0, planned - len(runs)),
        "status_counts": dict(sorted(counts.items())), "terminal_attempts": terminal,
        "failure_rate": counts["FAILED"] / terminal if terminal else None,
        "failure_rate_denominator": "completed plus failed run records; pending runs excluded",
        "failure_categories": dict(sorted(Counter(run.error_category or "UNCLASSIFIED"
            for run in runs if run.status == "FAILED").items())),
        "failure_kinds": dict(sorted(Counter(run.failure_kind or "UNCLASSIFIED"
            for run in runs if run.status == "FAILED").items())),
        "token_usage": {"known_totals": tokens, "missing_runs_by_field": missing,
            "incomplete_usage_runs": cost_missing, "unreported_request_attempts": unreported_attempts,
            "note": "Known usage includes failed requests when reported; unknown usage is never assumed zero."},
        "cost": {"pricing": pricing, "currency": pricing.get("currency") if pricing else None,
            "known_cost": float(known_cost) if pricing is not None else None,
            "total_cost": float(known_cost) if cost_available else None,
            "missing_usage_runs": cost_missing,
            "unreported_request_attempts": unreported_attempts,
            "successful_distinct_submissions": successful_submissions,
            "cost_per_successful_submission": float(known_cost) / successful_submissions
                if cost_available and successful_submissions else None,
            "reason": "Explicit provider pricing is not configured" if pricing is None else
                "Some requested runs have unreported token usage; known cost is a partial subtotal" if cost_missing else
                "No successfully graded submission" if not successful_submissions else None,
            "basis": "All known experiment request usage, including failed attempts, divided by successful distinct submissions"},
        "latency": _latencies(runs),
    }


def analyze_experiment(db, assignment_id: UUID, experiment_id: UUID, *, actor) -> dict:
    from app.services.experiment_service import get_experiment
    from app.reliability.control import input_change_category
    from app.reliability.adversarial import summarize_adversarial

    experiment = get_experiment(db, assignment_id, experiment_id, actor=actor)
    annotations = list(db.scalars(select(HumanEvaluation).where(
        HumanEvaluation.experiment_id == experiment.id,
        HumanEvaluation.assignment_id == experiment.assignment_id,
    ).options(selectinload(HumanEvaluation.results)).order_by(HumanEvaluation.created_at, HumanEvaluation.id)))
    config = experiment.analysis_config or {}
    tolerance = config.get("tolerance_percentage_points", 5)
    metric_options = {"tolerance": tolerance, "ordinal_boundaries": config.get("ordinal_boundaries"),
        "bootstrap_samples": config.get("bootstrap_samples", 1000), "bootstrap_seed": config.get("bootstrap_seed", 0)}
    maximum = sum(float(item["max_marks"]) for item in experiment.rubric_snapshot)
    if maximum <= 0:
        raise GradingError(409, "Experiment rubric has no positive maximum")
    annotation_by_entry = {}
    for annotation in annotations:
        annotation_by_entry.setdefault(annotation.experiment_submission_id, []).append(annotation)
    submissions, all_runs, incompatible_runs, incompatible_annotations, stale_adjudications = [], [], [], [], []
    for entry in experiment.entries:
        completed = []
        run_rows = []
        for attempt in entry.attempts:
            run = attempt.run
            if run is not None:
                all_runs.append(run)
            checked = _run_scores(run, experiment, entry) if run is not None else None
            if run is not None and run.status == "COMPLETED" and checked is None:
                incompatible_runs.append(str(run.id))
            run_rows.append({"repetition": attempt.repetition_index, "run_id": str(run.id) if run else None,
                "status": run.status if run else attempt.status, "error_category": run.error_category if run else attempt.error_category,
                "score_percentage": checked[1] if checked else None,
                "provider_request_ms": run.request_duration_ms if run else None})
            if checked:
                completed.append((run, checked[0], checked[1]))
        latest_humans, adjudications = {}, []
        for annotation in annotation_by_entry.get(entry.id, []):
            scores = _human_scores(annotation, experiment, entry)
            if scores is None:
                incompatible_annotations.append(str(annotation.id))
                continue
            item = (annotation, scores)
            if annotation.status == "ADJUDICATED":
                adjudications.append(item)
            elif annotation.status == "SUBMITTED":
                old = latest_humans.get(annotation.evaluator_id)
                if old is None or annotation.version > old[0].version:
                    latest_humans[annotation.evaluator_id] = item
        independent = sorted(latest_humans.values(), key=lambda item: str(item[0].evaluator_id))
        latest_ids = {str(annotation.id) for annotation, _ in independent}
        current_adjudications = []
        for annotation, scores in adjudications:
            if len(annotation.adjudicates_ids) >= 2 and set(annotation.adjudicates_ids) <= latest_ids:
                current_adjudications.append((annotation, scores))
            else:
                stale_adjudications.append(str(annotation.id))
        adjudications = current_adjudications
        selected = [adjudications[-1]] if adjudications else independent
        reference = {criterion["criterion_id"]: statistics.mean(scores[criterion["criterion_id"]]
            for _, scores in selected) for criterion in experiment.rubric_snapshot} if selected else None
        model_mean = statistics.mean(item[2] for item in completed) if completed else None
        human_percentage = sum(reference.values()) / maximum * 100 if reference is not None else None
        criterion_rows = []
        for criterion in experiment.rubric_snapshot:
            identity = criterion["criterion_id"]
            values = [checked[0][identity] if checked else None for checked in [
                _run_scores(attempt.run, experiment, entry) if attempt.run is not None else None for attempt in entry.attempts]]
            criterion_rows.append({"criterion_id": identity, "name": criterion["name"],
                "max_marks": float(criterion["max_marks"]), "consistency": repeated_consistency(values, include_pairwise=False),
                "human_reference": reference[identity] if reference else None,
                "human_independent_scores": [scores[identity] for _, scores in independent]})
        human_scores = [sum(scores.values()) / maximum * 100 for _, scores in independent]
        submissions.append({
            "entry_id": str(entry.id), "submission_id": str(entry.submission_id),
            "source_sha256": entry.source_sha256,
            "objective_run_id_snapshot": str(entry.objective_run_id_snapshot) if entry.objective_run_id_snapshot else None,
            "current_input_change": input_change_category(db, experiment, entry),
            "runs": run_rows,
            "consistency": repeated_consistency([row["score_percentage"] for row in run_rows]),
            "model_mean_percentage": model_mean, "human_reference_percentage": human_percentage,
            "human_reference_method": "latest_adjudication" if adjudications else "mean_latest_independent_evaluators" if selected else None,
            "human_reference_annotations": [{"id": str(annotation.id), "evaluator_id": str(annotation.evaluator_id),
                "version": annotation.version, "status": annotation.status} for annotation, _ in selected],
            "human_disagreement": repeated_consistency(human_scores, include_pairwise=False),
            "independent_human_evaluator_count": len(independent), "criteria": criterion_rows,
        })
    adversarial = summarize_adversarial(db, experiment)
    variants = {case["variant_entry_id"] for case in adversarial["cases"]}
    for submission in submissions:
        submission["included_in_primary_agreement"] = submission["entry_id"] not in variants
    primary = [row for row in submissions if row["included_in_primary_agreement"]]
    agreement_result = agreement([row["model_mean_percentage"] for row in primary],
        [row["human_reference_percentage"] for row in primary], **metric_options)
    criterion_analysis = []
    for index, criterion in enumerate(experiment.rubric_snapshot):
        rows = [submission["criteria"][index] for submission in submissions]
        primary_rows = [submission["criteria"][index] for submission in primary]
        maximum_marks = float(criterion["max_marks"])
        criterion_analysis.append({"criterion_id": criterion["criterion_id"], "name": criterion["name"],
            "max_marks": maximum_marks, "score_unit": "raw criterion marks",
            "mean_within_submission_variance": statistics.mean(values) if (values := [
                row["consistency"]["variance"] for row in rows if row["consistency"]["variance"] is not None]) else None,
            "variance_sample_size": len(values), "variance_missing": len(rows) - len(values),
            "variance_scope": "all experiment entries; agreement excludes registered adversarial variants",
            "agreement": agreement([row["consistency"]["mean"] for row in primary_rows],
                [row["human_reference"] for row in primary_rows],
                tolerance=tolerance / 100 * maximum_marks, ordinal_boundaries=None,
                bootstrap_samples=metric_options["bootstrap_samples"], bootstrap_seed=metric_options["bootstrap_seed"], calculate_intervals=False),
        })
    data = {
        "analysis_version": ANALYSIS_VERSION,
        "experiment": {"id": str(experiment.id), "assignment_id": str(experiment.assignment_id),
            "name": experiment.name, "description": experiment.description, "hypothesis": experiment.hypothesis,
            "status": experiment.status, "provider": experiment.provider, "model": experiment.model,
            "prompt_version": experiment.prompt_version, "generation_config": experiment.generation_config,
            "rubric_sha256": experiment.rubric_sha256, "rubric_snapshot": experiment.rubric_snapshot,
            "repetitions": experiment.repetitions, "analysis_config": config},
        "dataset": {"description": experiment.description, "assignments": 1, "submissions": len(submissions),
            "human_evaluators": len({annotation.evaluator_id for annotation in annotations}),
            "human_annotation_versions": len(annotations), "planned_runs": len(submissions) * experiment.repetitions,
            "created_runs": len(all_runs), "compatible_completed_runs": sum(row["consistency"]["n"] for row in submissions),
            "primary_independent_entries": len(primary), "adversarial_variant_entries_excluded": len(variants),
            "paired_submissions": agreement_result["n"], "unpaired_submissions": agreement_result["missing_pairs"]},
        "consistency_unit": "percentage of the same frozen applicable LLM maximum within each submission",
        "submissions": submissions, "human_agreement": agreement_result, "criterion_results": criterion_analysis,
        "operational": _operational(all_runs, sum(row["consistency"]["n"] > 0 for row in submissions),
            len(submissions) * experiment.repetitions, experiment.pricing),
        "excluded": {"incompatible_completed_run_ids": incompatible_runs,
            "incompatible_human_annotation_ids": incompatible_annotations,
            "stale_adjudication_ids": stale_adjudications,
            "adversarial_variant_entry_ids_from_primary_agreement": sorted(variants)},
        "provenance": {"experiment_configuration_sha256": _digest({
            "provider": experiment.provider, "model": experiment.model, "prompt_version": experiment.prompt_version,
            "generation_config": experiment.generation_config, "rubric_sha256": experiment.rubric_sha256,
            "analysis_config": config, "pricing": experiment.pricing}),
            "human_annotation_versions": [{"id": str(annotation.id), "version": annotation.version,
                "status": annotation.status} for annotation in annotations],
            "run_ids": [str(run.id) for run in all_runs]},
        "adversarial": adversarial,
        "limitations": [
            "Repeated-run consistency measures stochastic variation, not correctness or agreement with experts.",
            "Correlation is not agreement; high ICC does not establish absence of bias.",
            "Human references are latest adjudications or arithmetic means of latest independent annotations, not infallible truth.",
            "Model means and human references contribute one pair per submission; repetitions are not independent population units.",
            "Registered adversarial variant entries are excluded from primary agreement and its bootstrap to avoid treating related variants as independent subjects; they remain in consistency and operational summaries.",
            "Bootstrap intervals condition on observed repetition/annotation means and use submission resampling; a small convenience dataset limits generalization.",
            "Totals use percentages of the same frozen rubric maximum; criterion errors remain on their own raw-mark scales and are not pooled.",
            "Failed, pending, missing and incompatible runs do not contribute zero scores.",
            "Prompt injection indicators are not penalties; valid output alone does not demonstrate adversarial resistance.",
            "Provider request duration excludes queue time; worker wall duration includes retry backoff.",
        ],
    }
    data["analysis_sha256"] = _digest(data)
    return data
