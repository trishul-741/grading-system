"""Exercise hosted generation and approval on an isolated draft assignment."""

import json
from pathlib import Path
import sys
import time
from urllib.request import Request, urlopen
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.auth.config import AuthSettings
from app.auth.service import issue_session
from app.database import SessionLocal
from app.models import Assignment, User
from app.models.test_generation import TestGenerationJob

SOURCE = r'''#include <iostream>
#include <vector>
using namespace std;
int main() {
    int n;
    if (!(cin >> n)) return 1;
    vector<long long> nums(n), answer(n, 1);
    for (auto &value : nums) cin >> value;
    long long prefix = 1;
    for (int i = 0; i < n; ++i) {
        answer[i] = prefix;
        prefix *= nums[i];
    }
    long long suffix = 1;
    for (int i = n - 1; i >= 0; --i) {
        answer[i] *= suffix;
        suffix *= nums[i];
    }
    for (int i = 0; i < n; ++i) cout << answer[i] << (i + 1 == n ? '\n' : ' ');
}
'''

with SessionLocal() as db:
    parent = db.get(Assignment, UUID("58ada40d-f311-4be8-be4a-2c01297137b2"))
    token = issue_session(db, db.get(User, parent.created_by), AuthSettings()).access_token


def api(path, method="GET", body=None):
    request = Request("http://127.0.0.1:5173/api" + path,
                      data=json.dumps(body).encode() if body is not None else None, method=method,
                      headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with urlopen(request, timeout=30) as response:
        return json.loads(response.read()) if response.status != 204 else None


report = {}
reuse_job = len(sys.argv) > 1 and "--new" not in sys.argv
keep_pending = "--keep-pending" in sys.argv
try:
    assignment = api(f"/assignments/{sys.argv[1]}") if len(sys.argv) > 1 else api("/assignments/", "POST", {
        "title": "[TEST] LLM reference-based test generation " + str(uuid4())[:8],
        "description": "Read n integers. Print the product of all other elements for each position. Use O(n) time and no division.",
        "language": "CPP", "constraints": "2 <= n <= 6. -3 <= nums[i] <= 3. All products fit signed 32-bit integers.",
        "input_format": "First line contains integer n. Second line contains exactly n space-separated integers.",
        "output_format": "Print exactly n space-separated integer products in input order followed by a newline.",
    })
    base = f"/assignments/{assignment['id']}"
    if len(sys.argv) <= 1:
        api(base + "/reference-solution/", "POST", {"language": "CPP", "source_code": SOURCE})
    request_body = {"request_id": str(uuid4()), "count": 3, "categories": ["NORMAL", "EDGE", "BOUNDARY"],
                    "instructions": "Include one case without zeros, one with exactly one zero, and one with two zeros. Use distinct inputs."}
    job = api(base + "/test-generation/")[0] if reuse_job else api(base + "/test-generation/", "POST", request_body)
    if reuse_job:
        with SessionLocal() as db:
            request_body = {**request_body, "request_id": str(db.get(TestGenerationJob, UUID(job["id"])).request_id)}
    same = api(base + "/test-generation/", "POST", request_body)
    assert same["id"] == job["id"]
    report.update({"assignment_id": assignment["id"], "assignment_status": assignment["status"], "job_id": job["id"], "request": request_body})
    print(json.dumps(report), flush=True)
    deadline = time.monotonic() + 600
    while True:
        job = next(item for item in api(base + "/test-generation/") if item["id"] == job["id"])
        print(json.dumps({key: job[key] for key in ["status", "attempt_count", "error_category", "next_attempt_at"]}), flush=True)
        if job["status"] in {"COMPLETED", "FAILED"}:
            break
        assert time.monotonic() < deadline, "Generation still pending after verification window"
        time.sleep(10)
    report["job"] = job
    assert job["status"] == "COMPLETED", job["error_message"]
    cases = [case for case in api(base + "/tests/") if case["id"] in job["generated_test_ids"]]
    assert len(cases) == 3
    invalid, valid = [], []
    for case in cases:
        values = list(map(int, case["input"].split()))
        n, nums = values[0], values[1:]
        if 2 <= n <= 6 and n == len(nums) and all(-3 <= number <= 3 for number in nums):
            valid.append(case)
        else:
            invalid.append(case)
        expected = []
        for index in range(n):
            product = 1
            for position, number in enumerate(nums):
                if position != index:
                    product *= number
            expected.append(product)
        assert list(map(int, case["expected_output"].split())) == expected
        assert case["status"] == "VALIDATED" and case["source"] == "LLM" and case["visibility"] == "HIDDEN"
    report["before_approval"] = cases
    for case in invalid:
        api(base + f"/tests/{case['id']}/reject", "POST")
    assert valid, "No generated cases satisfied the problem constraints"
    approved_count = 0
    if not keep_pending:
        approved = api(base + f"/tests/{valid[0]['id']}/approve", "POST")
        assert approved["status"] == "APPROVED"
        approved_count = 1
    remaining = [case for case in api(base + "/tests/") if case["id"] in job["generated_test_ids"]]
    assert sum(case["status"] == "APPROVED" for case in remaining) == approved_count
    assert sum(case["status"] == "VALIDATED" for case in remaining) == len(valid) - approved_count
    assert sum(case["status"] == "REJECTED" for case in remaining) == len(invalid)
    repeated = api(base + "/test-generation/", "POST", request_body)
    assert repeated["id"] == job["id"] and repeated["status"] == "COMPLETED"
    assert len([case for case in api(base + "/tests/") if case["id"] in job["generated_test_ids"]]) == 3
    report.update({"after_approval": remaining, "independent_oracle_passed": 3,
                   "duplicate_request_reused_job": True, "approved_from_batch": approved_count,
                   "constraint_violations_rejected": len(invalid),
                   "pending_instructor_review_count": len(valid) - approved_count, "existing_assignment_tests_modified": False})
    filename = "llm-test-generation-additional-verification.json" if "--new" in sys.argv else "llm-test-generation-verification.json"
    (ROOT / "outputs" / filename).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"result": "PASS", "cases": 3, "approved": approved_count, "pending": len(valid) - approved_count, "rejected": len(invalid), "assignment_id": assignment["id"]}), flush=True)
finally:
    api("/auth/logout", "POST")
