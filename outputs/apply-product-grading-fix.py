"""Align assignment fixtures with the submitted program and enqueue both engines."""

import hashlib
import json
from pathlib import Path
import sys
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import select

from app.database import SessionLocal
from app.enums import TestStatus
from app.models import Assignment, LLMGradingRun, ObjectiveGradingRun, Submission, TestCase, User
from app.schemas.assignment import AssignmentUpdate
from app.schemas.test_case import TestCaseUpdate
from app.services.assignment_service import update_assignment
from app.services.llm_grading_service import enqueue_llm_grading
from app.services.objective_grading_service import enqueue_objective_grading
from app.services.test_case_service import approve_test_case, update_test_case, validate_test_case


ASSIGNMENT_ID = UUID("58ada40d-f311-4be8-be4a-2c01297137b2")
SUBMISSION_ID = UUID("aa8b9a34-1510-464e-81b2-06cb9749dd9e")
CASES = [
    (UUID("a89711cd-8d93-483f-8c92-35648afd1693"), "4\n1 2 3 4\n", "24 12 8 6\n"),
    (UUID("4fd67d68-bc3f-4dbb-8eb9-a7f4803b3d6e"), "5\n-1 1 0 -3 3\n", "0 0 9 0 0\n"),
]
REPORT = Path(__file__).with_name("product-grading-fix.json")


def main():
    with SessionLocal() as db:
        assignment = db.get(Assignment, ASSIGNMENT_ID)
        submission = db.get(Submission, SUBMISSION_ID)
        actor = db.get(User, assignment.created_by)
        if not actor.is_active:
            raise RuntimeError("Assignment instructor account is inactive")
        if REPORT.exists():
            report = json.loads(REPORT.read_text(encoding="utf-8"))
        else:
            report = {
                "assignment_id": str(assignment.id), "submission_id": str(submission.id),
                "source_sha256": hashlib.sha256(submission.source_code.encode()).hexdigest(),
                "before": {
                    "description": assignment.description, "constraints": assignment.constraints,
                    "input_format": assignment.input_format, "output_format": assignment.output_format,
                    "tests": [{"id": str(row.id), "input": row.input, "expected_output": row.expected_output}
                              for row in db.scalars(select(TestCase).where(TestCase.assignment_id == ASSIGNMENT_ID))],
                },
            }
            REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

        description = assignment.description
        note = "Submit a complete C++ program with main() that reads the specified standard input and prints the specified standard output."
        if note not in description:
            description += "\n\n" + note
        update_assignment(db, assignment, AssignmentUpdate(
            description=description,
            input_format="First line contains n. Second line contains n whitespace-separated integers nums[i]. Example input:\n4\n1 2 3 4",
            output_format="Print n whitespace-separated integers answer[i], followed by a newline. Example output:\n24 12 8 6",
            constraints="2 <= n <= 100000\n-30 <= nums[i] <= 30\nEvery prefix product, suffix product, and answer[i] fits a signed 32-bit integer.",
        ), actor=actor)
        for case_id, input_data, expected in CASES:
            row = db.get(TestCase, case_id)
            if row is None or row.assignment_id != ASSIGNMENT_ID:
                raise RuntimeError("Test case does not belong to this assignment")
            if row.input != input_data or row.expected_output != expected:
                row = update_test_case(db, row, TestCaseUpdate(input=input_data, expected_output=expected), actor=actor)
            if row.status == TestStatus.DRAFT:
                row = validate_test_case(db, row, actor=actor)
            if row.status == TestStatus.VALIDATED:
                row = approve_test_case(db, row, actor=actor)
            if row.status != TestStatus.APPROVED:
                raise RuntimeError("Corrected test is not approved")

        objective = db.get(ObjectiveGradingRun, UUID(report["objective_run_id"])) if "objective_run_id" in report else None
        if objective is None:
            objective = enqueue_objective_grading(db, ASSIGNMENT_ID, SUBMISSION_ID, actor=actor)
            report["objective_run_id"] = str(objective.id)
            REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        llm = db.get(LLMGradingRun, UUID(report["llm_run_id"])) if "llm_run_id" in report else None
        if llm is None:
            llm = enqueue_llm_grading(db, ASSIGNMENT_ID, SUBMISSION_ID, actor=actor)
        report.update(llm_run_id=str(llm.id), prompt_version=llm.prompt_version,
                      configuration_version=assignment.grading_config_version)
        REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"objective_run_id": str(objective.id), "objective_status": objective.status.value,
                          "llm_run_id": str(llm.id), "llm_status": llm.status,
                          "prompt_version": llm.prompt_version, "configuration_version": assignment.grading_config_version}))


if __name__ == "__main__":
    main()
