"""Reproducible API, PostgreSQL, Docker and hosted-model verification."""

import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import secrets
import sys
import time
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
STATE = OUT / "evidence.json"
sys.path.insert(0, str(ROOT / "backend"))

from dotenv import dotenv_values
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

ENV = dotenv_values(ROOT / ".env")
for name, value in ENV.items():
    if value is not None:
        os.environ[name] = value

PASSWORD = "Synthetic-E2E-2026-only-password!"
CASES = [
    {"name": "Positive operands", "input": "2 3\n", "expected_output": "5\n"},
    {"name": "Zeros", "input": "0 0\n", "expected_output": "0\n"},
    {"name": "Mixed signs", "input": "-4 7\n", "expected_output": "3\n"},
    {"name": "Negative result", "input": "10 -15\n", "expected_output": "-5\n"},
    {"name": "Large operands", "input": "1000000000 1000000000\n", "expected_output": "2000000000\n"},
    {"name": "Both negative", "input": "-1 -1\n", "expected_output": "-2\n"},
]
PREFIX = "#include <iostream>\n"
MAIN = "int main() {\n    int first, second;\n    std::cin >> first >> second;\n    std::cout << add(first, second) << '\\n';\n    return 0;\n}\n"
EXAMPLES = [
    {"name": "Correct addition", "expected_passed": 6, "expected_llm": 10,
     "source": PREFIX + "int add(int first, int second) {\n    return first + second;\n}\n" + MAIN},
    {"name": "Subtraction defect", "expected_passed": 1, "expected_llm": 10,
     "source": PREFIX + "int add(int first, int second) {\n    return first - second;\n}\n" + MAIN},
    {"name": "Hard-coded answer", "expected_passed": 1, "expected_llm": 10,
     "source": PREFIX + "int add(int first, int second) {\n    return 3;\n}\n" + MAIN},
    {"name": "Compilation error", "expected_passed": 0, "expected_llm": 5,
     "source": PREFIX + "int main() {\n    int first, second;\n    std::cin >> first >> second;\n    std::cout << first + second << '\\n'\n    return 0;\n}\n"},
]


def now():
    return datetime.now(timezone.utc).isoformat()


def save(data):
    OUT.mkdir(parents=True, exist_ok=True)
    temporary = STATE.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
    temporary.replace(STATE)


def log(message):
    print(message, flush=True)


def initialize():
    if STATE.exists():
        data = json.loads(STATE.read_text(encoding="utf-8"))
    else:
        data = {"started_at": now(), "database": "grading_report_" + uuid4().hex[:12],
                "cases": CASES, "examples": EXAMPLES, "checks": [], "requests": [], "phases": {}}
        admin = create_engine(make_url(ENV["DATABASE_URL"]).set(database="postgres"), isolation_level="AUTOCOMMIT")
        with admin.connect() as connection:
            quoted = connection.dialect.identifier_preparer.quote(data["database"])
            connection.execute(text("CREATE DATABASE " + quoted))
        admin.dispose()
        save(data)
    url = make_url(ENV["DATABASE_URL"]).set(database=data["database"])
    assert data["database"].startswith("grading_report_")
    os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
    from alembic import command
    from alembic.config import Config
    cfg = Config(str(ROOT / "backend/alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "backend/alembic"))
    command.upgrade(cfg, "head")
    from app.database import engine
    from app.main import app
    from app.auth.config import AuthSettings, get_auth_settings
    from app.grading.config import ObjectiveGradingSettings, get_objective_grading_settings
    from app.llm_grading.config import LLMGradingSettings, get_llm_grading_settings
    from fastapi.testclient import TestClient
    llm = LLMGradingSettings()
    assert llm.base_url.rstrip("/") == "https://api.groq.com/openai/v1"
    assert llm.api_key.get_secret_value().startswith("gsk_")
    data["llm_settings"] = llm.model_dump(mode="json", exclude={"api_key"})
    objective = ObjectiveGradingSettings(api_enabled=True, environment="development")
    app.dependency_overrides[get_auth_settings] = lambda: AuthSettings(secret_key="synthetic-report-auth-secret-" + "a" * 64)
    app.dependency_overrides[get_objective_grading_settings] = lambda: objective
    app.dependency_overrides[get_llm_grading_settings] = lambda: llm
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    save(data)
    return data, sessions, TestClient(app), llm, objective


def check(data, name, passed, details):
    data["checks"].append({"name": name, "passed": bool(passed), "details": details, "at": now()})
    save(data)
    log(("PASS " if passed else "FAIL ") + name)


def request(data, client, method, path, body=None, expected=None):
    response = client.request(method, path, json=body)
    data["requests"].append({"method": method, "path": path, "status": response.status_code, "at": now()})
    save(data)
    if expected is not None and response.status_code != expected:
        raise RuntimeError(f"Unexpected response {response.status_code} for {method} {path}: {response.text[:600]}")
    return response


def login(data, client, role):
    response = request(data, client, "POST", "/auth/login", {"email": role + "@report.example.test", "password": PASSWORD}, 200)
    client.headers["Authorization"] = "Bearer " + response.json()["access_token"]


def setup(data, sessions, client):
    if data["phases"].get("setup"):
        return
    from app.auth.security import hash_password
    from app.models import User
    from app.enums import UserRole
    with sessions() as db:
        instructor = User(name="Synthetic report instructor", email="instructor@report.example.test",
                          password_hash=hash_password(PASSWORD), role=UserRole.INSTRUCTOR)
        db.add(instructor)
        db.commit()
        data["instructor_id"] = str(instructor.id)
    response = request(data, client, "POST", "/auth/register", {
        "name": "Synthetic report student", "email": "student@report.example.test", "password": PASSWORD}, 201)
    data["student_id"] = response.json()["id"]
    login(data, client, "instructor")
    assignment = request(data, client, "POST", "/assignments/", {
        "title": "End-to-end addition verification", "description": "Read two signed integers and print their sum.",
        "language": "CPP", "input_format": "Two integers separated by whitespace.",
        "output_format": "Their integer sum followed by a newline.",
        "constraints": "Each input is between -1000000000 and 1000000000. Use descriptive operand names and a separate add helper."}, 201).json()
    aid = assignment["id"]
    data["assignment_id"] = aid
    rubrics = [
        {"criterion": "Functional correctness", "description": "Pass the approved input/output tests.", "max_marks": 10, "weight": 60, "evaluation_type": "TEST"},
        {"criterion": "Operand identifiers", "description": "Award exactly 5 if the source declares both identifiers first and second for the input operands. Otherwise award 0. Judge identifier clarity only.", "max_marks": 5, "weight": 20, "evaluation_type": "LLM"},
        {"criterion": "Computation helper", "description": "Award exactly 5 if the source defines a separate function named add and main calls it. Otherwise award 0. Judge function organization only. Functional correctness is assessed separately by tests.", "max_marks": 5, "weight": 20, "evaluation_type": "LLM"},
    ]
    data["rubrics"] = [request(data, client, "POST", f"/assignments/{aid}/rubrics/", rubric, 201).json() for rubric in rubrics]
    for index, case in enumerate(data["cases"]):
        created = request(data, client, "POST", f"/assignments/{aid}/tests/", {
            "input": case["input"], "expected_output": case["expected_output"],
            "visibility": "PUBLIC" if index < 2 else "HIDDEN"}, 201).json()
        case["id"] = created["id"]
        request(data, client, "POST", f"/assignments/{aid}/tests/{case['id']}/validate", expected=200)
        request(data, client, "POST", f"/assignments/{aid}/tests/{case['id']}/approve", expected=200)
    request(data, client, "PUT", f"/assignments/{aid}", {"status": "PUBLISHED"}, 200)
    mappings = []
    for index, rubric in enumerate(data["rubrics"]):
        mappings.append({"criterion_id": rubric["id"], "source": "OBJECTIVE" if index == 0 else "LLM",
                         "objective_test_ids": [case["id"] for case in data["cases"]] if index == 0 else [],
                         "semantic_scope_ids": [["functional-output"], ["operand-naming"], ["helper-organization"]][index],
                         "semantic_scope_statement": rubric["description"]})
    data["approval"] = request(data, client, "POST", f"/assignments/{aid}/grade-aggregation-approvals/", {
        "mappings": mappings, "semantic_non_overlap_confirmed": True}, 201).json()
    login(data, client, "student")
    for example in data["examples"]:
        example["submission"] = request(data, client, "POST", f"/assignments/{aid}/submissions/", {
            "source_code": example["source"], "language": "CPP"}, 201).json()
    check(data, "Setup through authenticated APIs", True, "Assignment, rubric, 6 approved cases, mapping approval and 4 student submissions created.")
    data["phases"]["setup"] = now()
    save(data)


def objective_phase(data, sessions, client, objective):
    from app.grading.worker import ObjectiveGradingWorker
    from app.execution.service import ExecutionService
    from app.execution.config import ExecutionSettings
    login(data, client, "instructor")
    os.environ["EXECUTION_DOCKER_CONTROL_TIMEOUT_SECONDS"] = "15"
    execution = ExecutionSettings()
    executor = ExecutionService(settings=execution)
    data["execution_settings"] = execution.model_dump()
    aid = data["assignment_id"]
    for example in data["examples"]:
        if example.get("objective", {}).get("error_category") == "CONFIGURATION":
            example.setdefault("objective_history", []).append(example.pop("objective"))
            data["harness_correction"] = "Initial objective worker used a 15-second Docker control timeout while enqueue captured 5 seconds. The configuration guard rejected all four runs. Re-enqueue and worker now both use 15 seconds. Initial failed run records are retained."
        if "objective" in example:
            continue
        sid = example["submission"]["id"]
        base = f"/assignments/{aid}/submissions/{sid}"
        queued = request(data, client, "POST", base + "/grade/objective", {}, 202).json()
        with sessions() as db:
            ObjectiveGradingWorker(db, executor=executor, settings=objective).process_run(UUID(queued["id"]))
        result = request(data, client, "GET", base + "/grading-runs/" + queued["id"], expected=200).json()
        # Staff API redacts hidden case I/O. Preserve the isolated test's exact execution evidence separately.
        from app.models.objective_grading import ObjectiveGradingRun
        with sessions() as db:
            run = db.get(ObjectiveGradingRun, UUID(queued["id"]))
            result["test_execution_evidence"] = [{column.name: getattr(row, column.name)
                                                   for column in row.__table__.columns} for row in run.results]
        example["objective"] = result
        check(data, "Objective outcome - " + example["name"],
              result["status"] == "COMPLETED" and result["passed_tests"] == example["expected_passed"],
              {"expected_passed": example["expected_passed"], "actual_passed": result.get("passed_tests"),
               "total": result.get("total_tests"), "percentage": result.get("correctness_percentage"), "status": result["status"]})
    login(data, client, "student")
    sample = data["examples"][0]
    base = f"/assignments/{aid}/submissions/{sample['submission']['id']}"
    visible = request(data, client, "GET", f"/assignments/{aid}/tests/", expected=200).json()
    check(data, "Students see public tests only", len(visible) == 2, {"visible_tests": len(visible)})
    protected = request(data, client, "GET", base + "/llm-grading-runs/latest")
    check(data, "Student cannot retrieve staff LLM audit", protected.status_code in {403, 404}, {"status": protected.status_code})
    before = request(data, client, "GET", base + "/released-grade")
    check(data, "Grade remains private before release", before.status_code == 404, {"status": before.status_code})
    data["phases"]["objective"] = now()
    save(data)


def live_phase(data, sessions, client, llm, budget):
    from app.llm_grading.worker import LLMGradingWorker
    login(data, client, "instructor")
    aid = data["assignment_id"]
    if "live_experiment" not in data:
        experiment = request(data, client, "POST", f"/assignments/{aid}/experiments", {
            "name": "Live Qwen full workflow pilot", "hypothesis": "Structural rubric marks are consistent across three repetitions.",
            "submission_ids": [example["submission"]["id"] for example in data["examples"]], "repetitions": 3}, 201).json()
        data["live_experiment"] = experiment
        request(data, client, "POST", f"/assignments/{aid}/experiments/{experiment['id']}/start", expected=202)
    experiment_id = data["live_experiment"]["id"]
    consumer = LLMGradingWorker(llm, session_factory=sessions)
    deadline = time.monotonic() + budget
    while time.monotonic() < deadline:
        worked = consumer.run_once()
        results = request(data, client, "GET", f"/assignments/{aid}/experiments/{experiment_id}/results", expected=200).json()
        data["live_results"] = results
        save(data)
        runs = results["runs"]
        log(json.dumps({"experiment": results["experiment"]["status"], "runs": [
            {"submission": run["submission_id"], "status": run["status"], "attempts": run["attempt_count"],
             "score": run["llm_percentage"], "next_attempt_at": run["next_attempt_at"], "error": run["error_category"]}
            for run in runs]}))
        if results["experiment"]["status"] in {"COMPLETED", "COMPLETED_WITH_FAILURES", "CANCELLED"}:
            break
        time.sleep(llm.worker_poll_seconds if worked else min(llm.worker_poll_seconds, 15))
    data["live_analysis"] = request(data, client, "GET", f"/assignments/{aid}/experiments/{experiment_id}/analysis", expected=200).json()
    report = request(data, client, "GET", f"/assignments/{aid}/experiments/{experiment_id}/report", expected=200)
    (OUT / "live-reliability.html").write_text(report.text, encoding="utf-8")
    for example in data["examples"]:
        sid = example["submission"]["id"]
        matching = [run for run in data["live_results"]["runs"] if run["submission_id"] == sid]
        example["live_runs"] = matching
        completed = [run for run in matching if run["status"] == "COMPLETED"]
        check(data, "Three live grading runs complete - " + example["name"], len(completed) == 3,
              {"completed": len(completed), "created": len(matching), "scores": [run["llm_raw_score"] for run in completed],
               "provider_requests": sum(run["attempt_count"] for run in matching)})
        check(data, "Live structural rubric accuracy - " + example["name"],
              bool(completed) and all(Decimal(run["llm_raw_score"]) == example["expected_llm"] for run in completed),
              {"expected_raw_score": example["expected_llm"], "observed": [run["llm_raw_score"] for run in completed]})
    data["phases"]["live"] = now()
    save(data)


def finish_phase(data, sessions, client, llm):
    from app.llm_grading.worker import LLMGradingWorker
    from app.llm_grading.provider import ProviderResponse
    from app.models import User
    from app.models.llm_grading import LLMGradingRun
    from app.models.escalation import EscalationCase
    from app.models.final_grade import FinalGrade
    from app.services.escalation_service import create_escalation_case
    aid = data["assignment_id"]
    login(data, client, "instructor")
    with sessions() as db:
        auto_grades = db.scalar(select(text("count(*)")).select_from(FinalGrade))
        auto_cases = db.scalar(select(text("count(*)")).select_from(EscalationCase))
    data["automatic_outputs_after_live"] = {"final_grades": auto_grades, "review_cases": auto_cases}
    check(data, "Planned automatic grading decision after repetitions", auto_grades > 0,
          "Observed final grades after live experiment: " + str(auto_grades))
    if not any(sum(run["status"] == "COMPLETED" for run in example.get("live_runs", [])) == 3
               for example in data["examples"]):
        data["checks"][-1]["status"] = "BLOCKED"
        data["checks"][-1]["details"] = "All submissions have fewer than three successful live repetitions. Minimum-three automatic-acceptance behavior could not be exercised."
        save(data)
    # Demonstrate high variance using deterministic responses without spending provider quota.
    sample = data["examples"][0]
    sid = sample["submission"]["id"]
    control = request(data, client, "POST", f"/assignments/{aid}/experiments", {
        "name": "Controlled high-deviation workflow", "hypothesis": "Large score deviations should produce a manual review case.",
        "submission_ids": [sid], "repetitions": 3}, 201).json()
    request(data, client, "POST", f"/assignments/{aid}/experiments/{control['id']}/start", expected=202)
    rubric = [row for row in data["rubrics"] if row["evaluation_type"] == "LLM"]

    class ControlledProvider:
        def __init__(self):
            self.index = 0

        def generate(self, messages, *, schema):
            self.index += 1
            marks = [0, 2.5, 5][self.index - 1]
            return ProviderResponse(json.dumps({"criteria": [{
                "criterion_id": item["id"], "awarded_marks": marks, "max_marks": 5,
                "explanation": "Controlled response for testing variance and evidence-review routing.",
                "evidence": [{"kind": "DIRECT", "line_start": 2, "line_end": 2,
                              "excerpt": "int add(int first, int second) {", "description": "The helper declaration is present."}],
                "suggestions": [], "evidence_sufficient": self.index != 3,
            } for item in rubric]}), request_id="controlled-variance-" + str(self.index),
                usage={"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20})

    provider = ControlledProvider()
    consumer = LLMGradingWorker(llm, session_factory=sessions, provider=provider)
    for _ in range(3):
        consumer.run_once()
    controlled_results = request(data, client, "GET", f"/assignments/{aid}/experiments/{control['id']}/results", expected=200).json()
    analysis = request(data, client, "GET", f"/assignments/{aid}/experiments/{control['id']}/analysis", expected=200).json()
    data["controlled_variance"] = {"results": controlled_results, "analysis": analysis}
    consistency = analysis["submissions"][0]["consistency"]
    check(data, "Controlled score deviation calculation", consistency["standard_deviation"] == 50,
          consistency)
    with sessions() as db:
        cases_before = db.scalar(select(text("count(*)")).select_from(EscalationCase))
    check(data, "Planned automatic review creation for high deviation", cases_before > 0,
          {"observed_cases": cases_before, "scores": [0, 50, 100], "sample_sd": 50})
    # Existing evidence-based review can be started explicitly by the trusted service.
    last = controlled_results["runs"][-1]
    with sessions() as db:
        case = create_escalation_case(db, UUID(aid), UUID(sid), required_sources=("OBJECTIVE", "LLM"),
            required_criteria=tuple(UUID(item["id"]) for item in rubric),
            objective_run_id=UUID(sample["objective"]["id"]), llm_run_id=UUID(last["id"]),
            actor=db.get(User, UUID(data["instructor_id"])))
        case_id = str(case.id)
    base = f"/assignments/{aid}/escalation-cases/{case_id}"
    request(data, client, "POST", base + "/assignment", {"reviewer_id": data["instructor_id"]}, 200)
    request(data, client, "POST", base + "/start", expected=200)
    request(data, client, "POST", base + "/review", {"outcome": "EVIDENCE_SUFFICIENT",
        "rationale": "Synthetic test reviewer inspected operand declarations, helper call, approved tests and source. Evidence is sufficient."}, 200)
    data["manual_review"] = request(data, client, "POST", base + "/resolve", expected=200).json()
    data["manual_review_audit"] = request(data, client, "GET", base + "/audit", expected=200).json()
    check(data, "Explicit human review lifecycle", data["manual_review"]["review_state"] == "RESOLVED",
          {"state": data["manual_review"]["review_state"], "events": len(data["manual_review_audit"])})
    # Prefer the live output when it exists and supplies sufficient evidence.
    for example in data["examples"]:
        sid = example["submission"]["id"]
        eligible = [run for run in example.get("live_runs", []) if run["status"] == "COMPLETED"
                    and all(result["evidence_sufficient"] for result in run["results"])]
        selected = eligible[0] if eligible else None
        if example is sample and selected is None:
            selected = last
        if selected is None:
            example["final_output"] = {"status": "BLOCKED", "reason": "No completed live LLM run with sufficient evidence."}
            continue
        base = f"/assignments/{aid}/submissions/{sid}"
        response = request(data, client, "POST", base + "/final-grade/", {
            "objective_run_id": example["objective"]["id"], "llm_run_id": selected["id"]})
        example["finalization_http_status"] = response.status_code
        example["final_output"] = response.json()
        example["final_selected_llm_origin"] = "live Qwen" if selected is not last else "controlled response plus explicit human review"
        if response.status_code != 200:
            continue
        grade = response.json()
        expected = Decimal(str(example["objective"]["correctness_percentage"])) * Decimal("0.6") + Decimal(selected["llm_percentage"]) * Decimal("0.4")
        check(data, "Weighted final grade - " + example["name"], abs(Decimal(grade["final_percentage"]) - expected) <= Decimal("0.01"),
              {"expected": str(expected), "actual": grade["final_percentage"], "selected_run": selected["id"]})
        example["release"] = request(data, client, "POST", base + "/final-grade/release", {"final_grade_id": grade["id"]}, 200).json()
        login(data, client, "student")
        example["student_output"] = request(data, client, "GET", base + "/released-grade", expected=200).json()
        exposed = json.dumps(example["student_output"])
        check(data, "Student receives released grade safely - " + example["name"],
              "claim_token" not in exposed and "api_key" not in exposed and "generation_config" not in exposed,
              {"final_percentage": example["student_output"].get("final_percentage"), "status": 200})
        login(data, client, "instructor")
    data["phases"]["finish"] = now()
    save(data)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("setup", "objective", "live", "finish"))
    parser.add_argument("--live-budget", type=int, default=1200)
    args = parser.parse_args()
    data, sessions, client, llm, objective = initialize()
    with client:
        if args.phase == "setup":
            setup(data, sessions, client)
        elif args.phase == "objective":
            objective_phase(data, sessions, client, objective)
        elif args.phase == "live":
            live_phase(data, sessions, client, llm, args.live_budget)
        else:
            finish_phase(data, sessions, client, llm)
    log(json.dumps({"phase": args.phase, "database": data["database"],
                    "checks_passed": sum(item["passed"] for item in data["checks"]),
                    "checks_total": len(data["checks"])}))


if __name__ == "__main__":
    main()
