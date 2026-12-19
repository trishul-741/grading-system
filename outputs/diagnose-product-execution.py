"""Isolated execution probes for the submitted Product Except Self method."""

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


HEADERS = """#include <vector>
#include <iostream>
#include <sstream>
#include <string>
using std::vector;
"""
DRIVER = """
int main() {
    std::string input;
    std::getline(std::cin, input);
    for (char &character : input) {
        if (character == '[' || character == ']' || character == ',') character = ' ';
    }
    std::istringstream stream(input);
    vector<int> nums;
    int value;
    while (stream >> value) nums.push_back(value);
    Solution solution;
    vector<int> answer = solution.productExceptSelf(nums);
    std::cout << '[';
    for (std::size_t index = 0; index < answer.size(); ++index) {
        if (index > 0) std::cout << ',';
        std::cout << answer[index];
    }
    std::cout << "]\\n";
    return 0;
}
"""


def main():
    with SessionLocal() as db:
        source = db.get(Submission, UUID("ce5aaeb5-8779-4b98-b66e-d9c336b3cb6c")).source_code
    probes = [
        ("Headers supplied, missing entry point", HEADERS + source, "[1,2,3,4]\n", None, "COMPILE_ERROR"),
        ("Original method with diagnostic JSON-array driver", HEADERS + source + DRIVER, "[1,2,3,4]\n", "[24,12,8,6]\n", "SUCCESS"),
        ("Original method with driver and zero-containing input", HEADERS + source + DRIVER, "[-1,1,0,-3,3]\n", "[0,0,9,0,0]\n", "RUNTIME_ERROR"),
    ]
    executor = ExecutionService()
    results = []
    for name, program, input_data, expected, expected_status in probes:
        result = executor.execute(ExecutionRequest(source_code=program, input_data=input_data))
        evidence = {
            "name": name, "input": input_data, "status": result.status.value,
            "expected_diagnostic_status": expected_status, "exit_code": result.exit_code,
            "stdout": result.stdout, "stderr": result.stderr[:1600],
            "error_category": result.error_category.value if result.error_category else None,
        }
        if expected is not None:
            evidence["expected_output"] = expected
            evidence["output_matches"] = outputs_match(result.stdout, expected)
        results.append(evidence)
        print(json.dumps(evidence), flush=True)
        assert result.status.value == expected_status
        if expected_status == "SUCCESS":
            assert evidence["output_matches"]
    Path(__file__).with_name("product-execution-diagnostic.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
