"""Shared assignment-level locking and versioning for grading configuration."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.assignment import Assignment


def lock_assignment_configuration(db: Session, assignment_id: UUID) -> Assignment:
    assignment = db.scalar(
        select(Assignment)
        .where(Assignment.id == assignment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if assignment is None:
        raise HTTPException(404, "Assignment not found")
    return assignment


def advance_grading_configuration_version(assignment: Assignment) -> int:
    version = assignment.grading_config_version
    if type(version) is not int or version >= 2_147_483_647:
        raise HTTPException(409, "Grading configuration version cannot be advanced")
    assignment.grading_config_version = version + 1
    return assignment.grading_config_version
