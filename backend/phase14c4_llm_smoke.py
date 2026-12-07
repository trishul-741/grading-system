"""Operator setup and readback for one live LLM run. This script never calls a provider."""

import argparse
import json
import os
from decimal import Decimal
from uuid import UUID

from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session


DATABASE = "grading_e2e_test"
REVISION = "c81b27e5d904"
TITLE = "Phase 14C.4 synthetic addition smoke test"
SOURCE = "int add(int a, int b) {\n    return a + b;\n}\nint main() { return add(2, 3) == 5 ? 0 : 1; }\n"
MAX_MARKS = Decimal("5.00")
PROVIDER = "openai_compatible"
MODEL = "gemini-3.5-flash-lite"
BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
FAILED_RUNS = {
    UUID("7834fc64-e5d8-40df-ba15-a06d7c13673e"): 297,
    UUID("24f45d87-0288-4768-b4c1-3d216d1c8713"): 312,
}
SUBMISSION_ID = UUID("1bc76d92-4aee-4b34-b2f6-6a14c3df8032")


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def verify_database(db):
    identity = db.execute(text("SELECT current_database(), version_num FROM alembic_version")).all()
    require(identity == [(DATABASE, REVISION)], "Unexpected database identity or revision")
    for table in ("objective_grading_runs", "grading_experiments"):
        count = db.scalar(text(f"SELECT count(*) FROM {table} WHERE status IN ('QUEUED', 'RUNNING')"))
        require(count == 0, f"Unexpected active work in {table}")


def verify_provider_environment():
    expected = {
        "LLM_GRADING_PROVIDER": PROVIDER,
        "LLM_GRADING_MODEL": MODEL,
        "LLM_GRADING_BASE_URL": BASE_URL,
        "LLM_GRADING_MAX_ATTEMPTS": "1",
        "LLM_GRADING_VALIDATION_ATTEMPTS": "1",
    }
    for name, value in expected.items():
        require(os.getenv(name) == value, f"Unexpected setting for {name}")


def fixture_runs(db):
    from app.models.llm_grading import LLMGradingRun

    return {run.id: run for run in db.scalars(select(LLMGradingRun).limit(4))}


def verify_fixture(db, run):
    from app.models import Assignment, Submission

    require(run.submission_id == SUBMISSION_ID, "Unexpected submission ID")
    assignment = db.get(Assignment, run.assignment_id)
    submission = db.get(Submission, run.submission_id)
    require(assignment is not None and assignment.title == TITLE, "Unexpected assignment")
    require(submission is not None and submission.source_code == SOURCE and submission.status == "SUBMITTED",
            "Unexpected submission")
    require((run.provider, run.model, run.prompt_version) == (PROVIDER, MODEL, "llm-rubric-v1"),
            "Unexpected provider, model, or prompt metadata")
    require(all(run.generation_config.get(name) == 1 for name in ("max_attempts", "validation_attempts")),
            "Persisted retry limits are not one")
    require(run.generation_config.get("base_url") == BASE_URL, "Unexpected persisted provider endpoint")
    require(len(run.rubric_snapshot) == 1 and Decimal(run.rubric_snapshot[0]["max_marks"]) == MAX_MARKS,
            "Unexpected rubric snapshot")
    return assignment


def failed_fingerprint(db, runs):
    fingerprints = []
    for run_id, duration in FAILED_RUNS.items():
        failed = runs.get(run_id)
        require(failed is not None, f"Historical failed run {run_id} is missing")
        verify_fixture(db, failed)
        require(failed.status == "FAILED" and failed.error_category == "PROVIDER_REQUEST"
                and failed.attempt_count == 1 and failed.request_duration_ms == duration
                and failed.claim_token is None and failed.completed_at is not None
                and not failed.results and failed.validated_criterion_count == 0
                and all(value is None for value in (failed.llm_raw_score, failed.llm_maximum_score, failed.llm_percentage)),
                f"Historical failed run {run_id} no longer matches the recorded outcome")
        fingerprints.append(db.scalar(text(
            "SELECT md5(to_jsonb(r)::text) FROM llm_grading_runs r WHERE id=:id"
        ), {"id": run_id}))
    return ":".join(fingerprints)


def setup(db, runs, fingerprint):
    from app.models import User
    from app.services.llm_grading_service import enqueue_llm_grading

    verify_provider_environment()
    require(runs.keys() == FAILED_RUNS.keys(), "Expected only the two historical failed runs before enqueue")
    assignment = verify_fixture(db, next(iter(runs.values())))
    instructor = db.get(User, assignment.created_by)
    run = enqueue_llm_grading(db, assignment.id, SUBMISSION_ID, actor=instructor)
    print(json.dumps({"run_id": str(run.id), "failed_fingerprint": fingerprint}))


def report(run):
    from app.llm_grading.validation import validate_response

    print(f"run={run.id} status={run.status} attempts={run.attempt_count} "
          f"provider={run.provider} model={run.model} prompt_version={run.prompt_version}")
    require(run.status in {"COMPLETED", "FAILED"} and run.completed_at is not None
            and run.claim_token is None, "Run is not terminal. Stop and inspect the queue.")
    if run.status == "FAILED":
        require(run.attempt_count <= 1 and not run.results and run.validated_criterion_count == 0
                and all(value is None for value in (run.llm_raw_score, run.llm_maximum_score, run.llm_percentage)),
                "Failed run has unexpected attempts, scores, or results")
        raise SystemExit(f"Grading failed with category {run.error_category}; no score or results persisted.")

    require(run.attempt_count == 1 and len(run.results) == run.validated_criterion_count == 1,
            "Expected one attempt and one persisted result")
    result = run.results[0]
    persisted = {"criteria": [{
        "criterion_id": str(result.criterion_id_snapshot), "awarded_marks": float(result.awarded_marks),
        "max_marks": float(result.max_marks), "explanation": result.explanation, "evidence": result.evidence,
        "suggestions": result.suggestions, "evidence_sufficient": result.evidence_sufficient,
    }]}
    validate_response(json.dumps(persisted), run.rubric_snapshot, SOURCE)
    locatable = any(item["kind"] == "DIRECT" for item in result.evidence)
    require(locatable and result.evidence_sufficient, "Expected sufficient, locatable direct evidence")
    require(result.max_marks == run.llm_maximum_score == MAX_MARKS
            and result.awarded_marks == run.llm_raw_score
            and result.awarded_marks / MAX_MARKS * 100 == run.llm_percentage,
            "Persisted criterion and aggregate scores disagree")
    print(f"criterion={result.criterion_id_snapshot} score={result.awarded_marks}/{result.max_marks} "
          f"percentage={run.llm_percentage} direct_evidence_validated=true result_count=1")
    require(result.awarded_marks == MAX_MARKS, "Validated score differs from the fixture expectation of 5.00")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("preflight", "setup", "ready", "report"))
    parser.add_argument("run_id", type=UUID, nargs="?")
    parser.add_argument("--failed-fingerprint")
    args = parser.parse_args()
    if args.action in {"ready", "report"}:
        require(args.run_id is not None and args.failed_fingerprint is not None,
                "Pass the new run ID and failed fingerprint to ready and report")
    else:
        require(args.run_id is None and args.failed_fingerprint is None,
                "Run ID and failed fingerprint are only used by ready and report")
    url = make_url(os.environ["DATABASE_URL"])
    require(url.get_backend_name() == "postgresql" and url.database == DATABASE,
            "DATABASE_URL must explicitly target grading_e2e_test")
    options = "-c statement_timeout=5000 -c lock_timeout=5000"
    if args.action != "setup":
        options += " -c default_transaction_read_only=on"
    engine = create_engine(url, connect_args={"connect_timeout": 5, "options": options})
    with Session(engine) as db:
        verify_database(db)
        runs = fixture_runs(db)
        fingerprint = failed_fingerprint(db, runs)
        if args.action == "preflight":
            require(runs.keys() == FAILED_RUNS.keys(), "Expected only the two historical failed runs")
            print(f"{DATABASE} at {REVISION}: both failed runs verified, no active grading work")
        elif args.action == "setup":
            setup(db, runs, fingerprint)
        else:
            require(fingerprint == args.failed_fingerprint, "A historical failed run changed")
            require(args.run_id not in FAILED_RUNS and set(runs) == FAILED_RUNS.keys() | {args.run_id},
                    "Expected both historical failed runs and exactly one new smoke run")
            print("Both historical failed-run fingerprints match the pre-enqueue baseline.")
            run = runs[args.run_id]
            verify_fixture(db, run)
            if args.action == "ready":
                verify_provider_environment()
                require(run.status == "QUEUED" and run.attempt_count == 0
                        and run.claim_token is None and not run.results, "Run is not a fresh queued smoke run")
                print(f"Verified {DATABASE} at {REVISION}: exactly one queued LLM run ({run.id})")
            else:
                report(run)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        raise SystemExit(f"Smoke command failed ({type(error).__name__}); no raw error details were emitted.") from None
