"""Explicit allowlist for a student's released grade and feedback."""

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class StudentObjectiveSummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    total_tests: int = Field(ge=1)
    passed_tests: int = Field(ge=0)
    failed_tests: int = Field(ge=0)
    summary: str = Field(min_length=1, max_length=160)


class StudentReleasedGradeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    assignment_id: UUID
    submission_id: UUID
    final_percentage: Decimal = Field(ge=0, le=100, decimal_places=2)
    feedback: str = Field(min_length=1, max_length=64)
    objective_summary: StudentObjectiveSummaryResponse | None
