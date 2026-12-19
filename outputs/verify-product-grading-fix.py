"""Read live staff API results with a short-lived, revoked verification session."""

import hashlib
import json
from pathlib import Path
import sys
from urllib.request import Request, urlopen
from uuid import UUID
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.auth.config import AuthSettings
from app.auth.service import issue_session
from app.database import SessionLocal
from app.models import Assignment, Submission, User


REPORT = Path(__file__).with_name("product-grading-fix.json")
report = json.loads(REPORT.read_text(encoding="utf-8"))
with SessionLocal() as db:
    assignment = db.get(Assignment, UUID(report["assignment_id"]))
    actor = db.get(User, assignment.created_by)
    submission = db.get(Submission, UUID(report["submission_id"]))
    assert hashlib.sha256(submission.source_code.encode()).hexdigest() == report["source_sha256"]
    token = issue_session(db, actor, AuthSettings()).access_token


def api(path, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = Request("http://127.0.0.1:5173/api" + path, data=data, method=method,
                      headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with urlopen(request, timeout=20) as response:
        return json.loads(response.read()) if response.status != 204 else None


try:
    base = f"/assignments/{report['assignment_id']}/submissions/{report['submission_id']}"
    workflow = api(base + "/grading-workflow")
    assert all(engine["latest_run"]["status"] == "COMPLETED" for engine in workflow["engines"])
    objective = api(base + "/grading-runs/latest")
    llm = api(base + "/llm-grading-runs/latest")
    assert objective["id"] == report["objective_run_id"] and objective["passed_tests"] == 2
    assert llm["id"] == report["llm_run_id"] and llm["validated_criterion_count"] == 3
    assert llm["prompt_version"] == "llm-rubric-v2"
    repeat = api(base + "/grading-workflow/dispatch", "POST", {"engine": "LLM"})
    assert repeat["run_id"] == llm["id"] and repeat["status"] == "COMPLETED"
    suite = ElementTree.parse(ROOT / "outputs/product-grading-fix-tests.xml").find(".//testsuite")
    report["verification"] = {
        "objective": {key: objective[key] for key in ["status", "total_tests", "passed_tests", "failed_tests", "correctness_percentage"]},
        "objective_results": [{key: row[key] for key in ["input_data", "expected_output", "actual_output", "outcome"]} for row in objective["results"]],
        "llm": {key: llm[key] for key in ["status", "attempt_count", "validated_criterion_count", "llm_raw_score", "llm_maximum_score", "llm_percentage", "prompt_version"]},
        "llm_criteria": [{key: row[key] for key in ["name", "awarded_marks", "max_marks"]} for row in llm["results"]],
        "authenticated_frontend_proxy": "PASSED", "completed_llm_dispatch_reused_run": True,
        "backend_tests": dict(suite.attrib),
    }
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["verification"], indent=2))
finally:
    api("/auth/logout", "POST")
