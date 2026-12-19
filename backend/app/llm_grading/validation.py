"""Validate all scores and evidence against immutable, trusted inputs."""

from decimal import Decimal
import json
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel, BeforeValidator, ConfigDict, Field, ValidationError, WithJsonSchema,
    model_validator,
)

from app.llm_grading.errors import ValidationFailure


def _numeric(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise ValueError("Marks must be JSON numbers")
    return value


def _safe_text(value):
    if not isinstance(value, str) or "\x00" in value:
        raise ValueError("Invalid text")
    value.encode("utf-8")
    return value


Score = Annotated[
    Decimal, BeforeValidator(_numeric),
    Field(ge=0, max_digits=9, decimal_places=2, allow_inf_nan=False),
    WithJsonSchema({"type": "number", "minimum": 0, "maximum": 9999999.99}),
]
Text = Annotated[str, BeforeValidator(_safe_text), Field(min_length=1, max_length=2000)]


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    kind: Literal["DIRECT", "INTERPRETATION", "MISSING"]
    line_start: int | None = Field(ge=1, strict=True)
    line_end: int | None = Field(ge=1, strict=True)
    excerpt: Text | None
    description: Text

    @model_validator(mode="after")
    def validate_region(self):
        if (self.line_start is None) != (self.line_end is None):
            raise ValueError("A line region requires both endpoints")
        if self.line_start is not None and self.line_end < self.line_start:
            raise ValueError("Line region is reversed")
        if self.kind == "DIRECT" and self.line_start is None and self.excerpt is None:
            raise ValueError("Direct evidence requires a locatable code region or excerpt")
        if self.kind == "MISSING" and (self.line_start is not None or self.excerpt is not None):
            raise ValueError("Missing evidence cannot claim a source location")
        return self


class CriterionEvaluation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    criterion_id: UUID
    awarded_marks: Score
    max_marks: Score
    explanation: Text
    evidence: list[Evidence] = Field(min_length=1, max_length=10)
    suggestions: list[Annotated[str, BeforeValidator(_safe_text), Field(min_length=1, max_length=1000)]] = Field(max_length=10)
    evidence_sufficient: bool = Field(strict=True)

    @model_validator(mode="after")
    def validate_evidence_sufficiency(self):
        missing_only = all(item.kind == "MISSING" for item in self.evidence)
        if self.evidence_sufficient and missing_only:
            raise ValueError("Sufficient evidence requires observable evidence or interpretation")
        if any(item.kind == "MISSING" for item in self.evidence) and self.evidence_sufficient:
            raise ValueError("Missing evidence must be reported as insufficient")
        return self


class Evaluation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    criteria: list[CriterionEvaluation] = Field(min_length=1, max_length=100)


def _object_without_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object field")
        result[key] = value
    return result


def validate_response(content: str, rubric_snapshot: list[dict], source: str,
                      max_response_bytes: int = 128 * 1024) -> Evaluation:
    """Reject invalid output in full. Never clamp, fill in, or trust totals."""
    try:
        if not isinstance(content, str) or len(content) > max_response_bytes:
            raise ValueError("Response size")
        if len(content.encode("utf-8")) > max_response_bytes:
            raise ValueError("Response size")
        raw = json.loads(content, parse_float=Decimal,
                         parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Non-finite number")),
                         object_pairs_hook=_object_without_duplicates)
        evaluation = Evaluation.model_validate(raw)
        trusted = {UUID(str(item["criterion_id"])): Decimal(str(item["max_marks"]))
                   for item in rubric_snapshot}
        if len(trusted) != len(rubric_snapshot) or not trusted:
            raise ValueError("Invalid trusted rubric")
        returned = [item.criterion_id for item in evaluation.criteria]
        if len(returned) != len(set(returned)) or set(returned) != set(trusted):
            raise ValueError("Criterion set mismatch")
        # Newline conventions differ between editor source and model excerpts.
        # Keep whitespace, token contents, and the cited line boundaries exact.
        comparison_source = source.replace("\r\n", "\n").replace("\r", "\n")
        lines = comparison_source.splitlines(keepends=True)
        for item in evaluation.criteria:
            maximum = trusted[item.criterion_id]
            if not maximum.is_finite() or maximum <= 0:
                raise ValueError("Invalid trusted maximum")
            if item.max_marks != maximum or item.awarded_marks > maximum:
                raise ValueError("Score mismatch")
            for evidence in item.evidence:
                if evidence.line_start is not None:
                    if evidence.line_start > len(lines) or evidence.line_end > len(lines):
                        raise ValueError("Invalid source region")
                    region = "".join(lines[evidence.line_start - 1:evidence.line_end])
                else:
                    region = comparison_source
                excerpt = evidence.excerpt
                if excerpt is not None:
                    excerpt = excerpt.replace("\r\n", "\n").replace("\r", "\n")
                if excerpt is not None and excerpt not in region:
                    raise ValueError("Unlocatable source excerpt")
            if len(json.dumps([entry.model_dump(mode="json") for entry in item.evidence])) > 65536:
                raise ValueError("Persisted evidence size")
            if len(json.dumps(item.suggestions)) > 16384:
                raise ValueError("Persisted suggestion size")
        return evaluation
    except (ValidationError, ValueError, TypeError, KeyError, UnicodeError, RecursionError):
        # Never expose validation input, source excerpts, or raw model content.
        raise ValidationFailure() from None
