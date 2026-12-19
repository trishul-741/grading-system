"""Verify current grading and read-only approval preview through the live API."""

import json
from pathlib import Path
import sys
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.auth.config import AuthSettings
from app.auth.service import issue_session
from app.database import SessionLocal
from app.models import Assignment, User

ASSIGNMENT = "58ada40d-f311-4be8-be4a-2c01297137b2"
SUBMISSION = "aa8b9a34-1510-464e-81b2-06cb9749dd9e"
REPORT = Path(__file__).with_name("final-grade-approval-verification.json")
with SessionLocal() as db:
    assignment = db.get(Assignment, UUID(ASSIGNMENT))
    actor = db.get(User, assignment.created_by)
    token = issue_session(db, actor, AuthSettings()).access_token


def api(path, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = Request("http://127.0.0.1:5173/api" + path, data=data, method=method,
                      headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with urlopen(request, timeout=30) as response:
        return json.loads(response.read()) if response.status != 204 else None


def assert_missing(path):
    try:
        api(path)
    except HTTPError as error:
        assert error.code == 404, error.code
    else:
        raise AssertionError("Expected pending instructor approval and release")


base = f"/assignments/{ASSIGNMENT}/submissions/{SUBMISSION}"
report = {"assignment_id": ASSIGNMENT, "submission_id": SUBMISSION}
try:
    assert_missing(base + "/final-grade/")
    assert_missing(base + "/final-grade/release")
    workflow = api(base + "/grading-workflow")
    version = workflow["configuration_version"]
    assert workflow["aggregation_approval"]["configuration_version"] == version
    report["configuration_version"] = version
    report["dispatch"] = []
    for engine in workflow["engines"]:
        latest = engine["latest_run"]
        if engine["required"] and (latest is None or latest["configuration_version"] != version or latest["status"] != "COMPLETED"):
            queued = api(base + "/grading-workflow/dispatch", "POST", {"engine": engine["engine"]})
            report["dispatch"].append(queued)
            print(json.dumps({"engine": engine["engine"], "dispatch": queued}), flush=True)
    deadline = time.monotonic() + 600
    while True:
        workflow = api(base + "/grading-workflow")
        required = [engine for engine in workflow["engines"] if engine["required"]]
        print(json.dumps({"runs": [{"engine": engine["engine"], **(engine["latest_run"] or {})} for engine in required]}), flush=True)
        assert all(engine["latest_run"]["status"] != "FAILED" for engine in required), "A grading engine failed"
        if all(engine["latest_run"]["status"] == "COMPLETED" and engine["latest_run"]["configuration_version"] == version for engine in required):
            break
        assert time.monotonic() < deadline, "Grading still pending after verification window"
        time.sleep(10)
    objective = api(base + "/grading-runs/latest")
    llm = api(base + "/llm-grading-runs/latest")
    preview = api(base + "/final-grade/preview", "POST", {"objective_run_id": objective["id"], "llm_run_id": llm["id"]})
    repeated = api(base + "/grading-workflow/dispatch", "POST", {"engine": "LLM"})
    assert repeated["run_id"] == llm["id"] and repeated["status"] == "COMPLETED"
    assert_missing(base + "/final-grade/")
    assert_missing(base + "/final-grade/release")
    report.update({
        "objective": {"configuration_version": version, **{key: objective[key] for key in ["id", "status", "total_tests", "passed_tests", "failed_tests", "correctness_percentage"]}},
        "objective_results": [{key: row[key] for key in ["input_data", "expected_output", "actual_output", "outcome"]} for row in objective["results"]],
        "llm": {"configuration_version": version, **{key: llm[key] for key in ["id", "status", "provider", "model", "prompt_version", "attempt_count", "validated_criterion_count", "llm_raw_score", "llm_maximum_score", "llm_percentage"]}},
        "llm_results": [{key: row[key] for key in ["name", "awarded_marks", "max_marks", "evidence_sufficient"]} for row in llm["results"]],
        "preview": preview,
        "duplicate_llm_request_reused_current_run": True,
        "final_grade_persisted": False,
        "grade_released": False,
        "approval_and_release_require_instructor_action": True,
    })
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)
finally:
    api("/auth/logout", "POST")
