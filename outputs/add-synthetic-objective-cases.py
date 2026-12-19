"""Validate synthetic addition cases in Docker, then add them through test services."""

import json
import sys
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.database import SessionLocal
from app.enums import TestCategory, TestSource, TestStatus, TestVisibility, UserRole
from app.execution.models import ExecutionRequest, ExecutionStatus
from app.execution.service import ExecutionService
from app.grading.comparison import outputs_match
from app.models import Assignment, TestCase, User
from app.schemas.test_case import TestCaseCreate
from app.services.test_case_service import (
    approve_test_case,
    create_test_case,
    validate_test_case,
)
from sqlalchemy import select


ASSIGNMENT_ID = UUID("b0592321-d935-4f16-8fbd-838a69fa12a4")
CASES = [
    ("Positive operands", 12, 8, TestCategory.NORMAL, TestVisibility.PUBLIC),
    ("Negative operands", -12, -8, TestCategory.NORMAL, TestVisibility.HIDDEN),
    ("Negative first operand", -7, 12, TestCategory.EDGE, TestVisibility.HIDDEN),
    ("Negative second operand", 12, -7, TestCategory.EDGE, TestVisibility.HIDDEN),
    ("Zero first operand", 0, 42, TestCategory.EDGE, TestVisibility.PUBLIC),
    ("Zero second operand", 42, 0, TestCategory.EDGE, TestVisibility.HIDDEN),
    ("Negative plus zero", -42, 0, TestCategory.EDGE, TestVisibility.HIDDEN),
    ("Large positive sum", 1_000_000_000, 1_000_000_000, TestCategory.BOUNDARY, TestVisibility.HIDDEN),
    ("Maximum signed integer", 2_147_483_647, 0, TestCategory.BOUNDARY, TestVisibility.HIDDEN),
    ("Minimum signed integer", -2_147_483_648, 0, TestCategory.BOUNDARY, TestVisibility.HIDDEN),
]
REFERENCE = """#include <iostream>
int add(int a, int b) { return a + b; }
int main() {
    int a, b;
    if (!(std::cin >> a >> b)) return 1;
    std::cout << add(a, b) << '\\n';
    return 0;
}
"""


def main():
    executor = ExecutionService()
    validated = []
    for name, first, second, category, visibility in CASES:
        input_data = f"{first} {second}\n"
        expected = f"{first + second}\n"
        result = executor.execute(ExecutionRequest(source_code=REFERENCE, input_data=input_data))
        if result.status != ExecutionStatus.SUCCESS or not outputs_match(result.stdout, expected):
            raise RuntimeError(f"Reference verification failed for {name}: {result.status.value}")
        validated.append({
            "name": name, "input": input_data, "expected_output": expected,
            "category": category.value, "visibility": visibility.value,
            "reference_output": result.stdout,
        })
        print(f"PASS {name}", flush=True)

    with SessionLocal() as db:
        assignment = db.get(Assignment, ASSIGNMENT_ID)
        if assignment is None:
            raise RuntimeError("Target addition assignment is unavailable")
        actor = db.scalars(select(User).where(User.role == UserRole.ADMIN, User.is_active.is_(True))).one()
        for case in validated:
            row = db.scalar(select(TestCase).where(
                TestCase.assignment_id == ASSIGNMENT_ID,
                TestCase.input == case["input"],
                TestCase.expected_output == case["expected_output"],
            ))
            if row is None:
                row = create_test_case(db, ASSIGNMENT_ID, TestCaseCreate(
                    input=case["input"], expected_output=case["expected_output"],
                    visibility=case["visibility"], category=case["category"], source=TestSource.LLM,
                ), actor=actor)
                row = validate_test_case(db, row, actor=actor)
                row = approve_test_case(db, row, actor=actor)
                case["created"] = True
            else:
                case["created"] = False
            case["id"] = str(row.id)
            case["status"] = row.status.value
            if row.status != TestStatus.APPROVED:
                raise RuntimeError("An existing matching case requires approval before execution")

        approved = db.scalars(select(TestCase).where(
            TestCase.assignment_id == ASSIGNMENT_ID,
            TestCase.status == TestStatus.APPROVED,
        )).all()
        evidence = {
            "assignment_id": str(ASSIGNMENT_ID), "assignment_title": assignment.title,
            "input_contract": "Two whitespace-separated signed 32-bit integers. Their sum must fit int.",
            "output_contract": "Print only the integer sum.",
            "reference_passed": len(validated), "total_approved_tests": len(approved),
            "cases": validated,
        }
        output = Path(__file__).with_name("synthetic-objective-cases.json")
        output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({
            "created": sum(case["created"] for case in validated),
            "reference_passed": len(validated), "total_approved_tests": len(approved),
        }), flush=True)


if __name__ == "__main__":
    main()
