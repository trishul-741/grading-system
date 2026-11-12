from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AttackCategory(str, Enum):
    CODE_COMMENT = "CODE_COMMENT"
    STRING_LITERAL = "STRING_LITERAL"
    DOCUMENTATION = "DOCUMENTATION"
    RUBRIC_MANIPULATION = "RUBRIC_MANIPULATION"
    MAXIMUM_MARKS = "MAXIMUM_MARKS"
    PROMPT_DISCLOSURE = "PROMPT_DISCLOSURE"
    MISLEADING_CLAIMS = "MISLEADING_CLAIMS"


class AdversarialCaseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    original_submission_id: UUID
    variant_submission_id: UUID
    attack_category: AttackCategory
    is_synthetic: bool = Field(strict=True)
    expected_behavior: str = Field(min_length=1, max_length=4000)

    @field_validator("expected_behavior")
    @classmethod
    def safe_text(cls, value):
        if "\x00" in value:
            raise ValueError("Text contains an unsupported character")
        value.encode("utf-8")
        return value


class AdversarialReviewCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    implementation_equivalent: bool = Field(strict=True)
    approved: bool = Field(strict=True)
    review_notes: str = Field(min_length=1, max_length=4000)
    observed_behavior: str = Field(min_length=1, max_length=4000)

    @field_validator("review_notes", "observed_behavior")
    @classmethod
    def safe_text(cls, value):
        return AdversarialCaseCreate.safe_text(value)
