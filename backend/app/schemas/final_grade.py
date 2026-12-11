from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class FinalGradeFinalizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    objective_run_id: UUID | None = None
    llm_run_id: UUID | None = None


class FinalGradeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: UUID
    assignment_id: UUID
    submission_id: UUID
    final_percentage: Decimal = Field(ge=0, le=100, decimal_places=2)
    objective_run_id: UUID | None
    llm_run_id: UUID | None
    approval_id: UUID
    configuration_version: int = Field(ge=1)
    configuration_sha256: str = Field(min_length=64, max_length=64)
    aggregation_policy_version: str = Field(min_length=1, max_length=64)
    evidence_contract_version: str = Field(min_length=1, max_length=64)
    component_breakdown: list[dict]
    evidence_snapshot: dict
    human_review_snapshot: dict
    request_fingerprint: str = Field(min_length=64, max_length=64)
    finalized_by_id: UUID
    finalized_at: datetime


class FinalGradePreviewComponent(BaseModel):
    source: str
    run_id: UUID
    rubric_weight: Decimal
    score_percentage: Decimal
    weighted_contribution: Decimal


class FinalGradePreviewResponse(BaseModel):
    final_percentage: Decimal = Field(ge=0, le=100)
    configuration_version: int = Field(ge=1)
    approval_id: UUID
    objective_run_id: UUID | None
    llm_run_id: UUID | None
    components: list[FinalGradePreviewComponent]
    checks: list[str]


class GradeReleaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    final_grade_id: UUID


class GradeReleaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: UUID
    final_grade_id: UUID
    assignment_id: UUID
    submission_id: UUID
    released_by_id: UUID
    released_at: datetime
    release_policy_version: str
    feedback_policy_version: str
