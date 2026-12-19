"""Check the updated submission with its declared length-prefixed input format."""

import json
from pathlib import Path
import sys
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.database import SessionLocal
from app.execution.models import ExecutionRequest
from app.execution.service import ExecutionService
from app.grading.comparison import outputs_match
from app.models import Submission


with SessionLocal() as db:
    source = db.get(Submission, UUID("aa8b9a34-1510-464e-81b2-06cb9749dd9e")).source_code

executor = ExecutionService()
results = []
for input_data, expected in [
    ("4\n1 2 3 4\n", "24 12 8 6\n"),
    ("5\n-1 1 0 -3 3\n", "0 0 9 0 0\n"),
]:
    result = executor.execute(ExecutionRequest(source_code=source, input_data=input_data))
    passed = result.status.value == "SUCCESS" and outputs_match(result.stdout, expected)
    evidence = {"input": input_data, "expected_output": expected, "actual_output": result.stdout,
                "execution_status": result.status.value, "passed": passed}
    results.append(evidence)
    print(json.dumps(evidence), flush=True)
    assert passed

Path(__file__).with_name("updated-product-execution-check.json").write_text(
    json.dumps(results, indent=2) + "\n", encoding="utf-8")
