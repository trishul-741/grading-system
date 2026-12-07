from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.reliability.evidence import EvidenceSource


class CriterionSourceMappingSnapshot(BaseModel):
    criterion_id: UUID
    source: EvidenceSource
    objective_test_ids: tuple[UUID, ...]
    semantic_scope_ids: tuple[str, ...]
    semantic_scope_statement: str


class CriterionSourceMappingInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    criterion_id: UUID
    source: EvidenceSource
    objective_test_ids: tuple[UUID, ...] = Field(default_factory=tuple, max_length=100)
    semantic_scope_ids: tuple[str, ...] = Field(min_length=1, max_length=16)
    semantic_scope_statement: str = Field(min_length=1, max_length=1000)


class GradeAggregationApprovalCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    mappings: tuple[CriterionSourceMappingInput, ...] = Field(min_length=1, max_length=50)
    semantic_non_overlap_confirmed: Literal[True]


class GradeAggregationApprovalResponse(BaseModel):
    id: UUID
    assignment_id: UUID
    configuration_version: int
    configuration_sha256: str
    semantic_non_overlap_confirmed: bool
    policy_version: str
    approved_by_id: UUID
    approved_at: datetime
    mapping_snapshot: tuple[CriterionSourceMappingSnapshot, ...]

    model_config = ConfigDict(from_attributes=True)
