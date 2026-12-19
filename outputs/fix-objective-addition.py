"""Standardize the synthetic addition fixture and queue a corrected submission."""

import json
import sys
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import select

from app.database import SessionLocal
from app.enums import TestStatus, UserRole
from app.models import Assignment, ObjectiveGradingRun, Submission, TestCase, User
from app.schemas.assignment import AssignmentUpdate
from app.schemas.submission import SubmissionCreate
from app.schemas.test_case import TestCaseUpdate
from app.services.assignment_service import update_assignment
from app.services.objective_grading_service import enqueue_objective_grading
from app.services.submission_service import create_submission
from app.services.test_case_service import approve_test_case, update_test_case, validate_test_case


ASSIGNMENT_ID = UUID("b0592321-d935-4f16-8fbd-838a69fa12a4")
ORIGINAL_SUBMISSION_ID = UUID("81290ff6-623e-491b-9b33-4fb8f5dbb6a2")
ORIGINAL_CASES = [
    (UUID("487d8b05-6099-4483-90d9-15aac753ad1a"), "0 0\n", "0\n"),
    (UUID("9bb1b816-f6c1-4472-8f7b-fd4c22cc19e0"), "1 2\n", "3\n"),
    (UUID("c9d17d50-a1e4-44da-8a15-aaf62b38d416"), "-5 5\n", "0\n"),
]
SOURCE = """#include <iostream>

int add(int a, int b) {
    return a + b;
}

int main() {
    int first, second;
    if (!(std::cin >> first >> second)) {
        return 1;
    }
    std::cout << add(first, second) << '\\n';
    return 0;
}
"""
REPORT = Path(__file__).with_name("objective-addition-fix.json")


def main():
    with SessionLocal() as db:
        admin = db.scalars(select(User).where(User.role == UserRole.ADMIN, User.is_active.is_(True))).one()
        assignment = db.get(Assignment, ASSIGNMENT_ID)
        original = db.get(Submission, ORIGINAL_SUBMISSION_ID)
        student = db.get(User, original.student_id)
        cases = []
        for case_id, input_data, expected in ORIGINAL_CASES:
            row = db.get(TestCase, case_id)
            if row is None or row.assignment_id != ASSIGNMENT_ID:
                raise RuntimeError("Original test case does not belong to the target assignment")
            cases.append((row, input_data, expected))

        if REPORT.exists():
            report = json.loads(REPORT.read_text(encoding="utf-8"))
        else:
            report = {
                "assignment_id": str(ASSIGNMENT_ID),
                "original_submission_id": str(original.id),
                "before": {
                    "description": assignment.description,
                    "constraints": assignment.constraints,
                    "input_format": assignment.input_format,
                    "output_format": assignment.output_format,
                    "source_code": original.source_code,
                    "tests": [{"id": str(row.id), "input": row.input, "expected_output": row.expected_output,
                               "status": row.status.value} for row, _, _ in cases],
                },
            }
            REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

        update_assignment(db, assignment, AssignmentUpdate(
            description="Implement int add(int a, int b), returning the sum. Submit a complete C++ program whose main reads the two integers from standard input, calls add, and prints only the sum. Synthetic test only.",
            constraints="Each input is a signed 32-bit integer. Their sum is guaranteed to fit a signed 32-bit integer.",
            input_format="One pair of whitespace-separated integers a and b on standard input.",
            output_format="Print only the integer sum a + b, followed by a newline. Omit prompts and demonstration output.",
        ), actor=admin)
        for row, input_data, expected in cases:
            if row.input != input_data or row.expected_output != expected:
                row = update_test_case(db, row, TestCaseUpdate(input=input_data, expected_output=expected), actor=admin)
            if row.status == TestStatus.DRAFT:
                row = validate_test_case(db, row, actor=admin)
            if row.status == TestStatus.VALIDATED:
                approve_test_case(db, row, actor=admin)
            if row.status != TestStatus.APPROVED:
                raise RuntimeError("A corrected test case is not approved")

        submission = db.scalar(select(Submission).where(
            Submission.assignment_id == ASSIGNMENT_ID,
            Submission.student_id == student.id,
            Submission.source_code == SOURCE,
        ).order_by(Submission.submitted_at.desc()))
        if submission is None:
            submission = create_submission(db, assignment, SubmissionCreate(
                source_code=SOURCE, language=assignment.language,
            ), actor=student)
        run = db.scalar(select(ObjectiveGradingRun).where(
            ObjectiveGradingRun.submission_id == submission.id,
            ObjectiveGradingRun.configuration_version == assignment.grading_config_version,
        ).order_by(ObjectiveGradingRun.queued_at.desc()))
        if run is None:
            run = enqueue_objective_grading(db, ASSIGNMENT_ID, submission.id, actor=admin)
        report.update({
            "submission_id": str(submission.id), "submission_number": submission.submission_number,
            "run_id": str(run.id), "status": run.status.value, "total_tests": run.total_tests,
            "corrected_source": SOURCE,
        })
        REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        Path(__file__).with_name("corrected-addition.cpp").write_text(SOURCE, encoding="utf-8")
        print(json.dumps({key: report[key] for key in (
            "submission_id", "submission_number", "run_id", "status", "total_tests",
        )}), flush=True)


if __name__ == "__main__":
    main()
