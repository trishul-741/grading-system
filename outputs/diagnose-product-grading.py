"""Inspect a saved grading attempt and optionally replay one provider request."""

import argparse
from decimal import Decimal
import json
from pathlib import Path
import re
import sys
from urllib.error import HTTPError
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from pydantic import ValidationError
from sqlalchemy import select

from app.database import SessionLocal
from app.llm_grading.config import LLMGradingSettings
from app.llm_grading.errors import ProviderError, ValidationFailure
from app.llm_grading.prompt import build_prompt
from app.llm_grading import provider as transport
from app.llm_grading.validation import Evaluation, validate_response
from app.models import LLMGradingRun, Submission
from app.reliability.config import settings_for_snapshot


RUN_ID = UUID("3502c341-95c9-40f5-baa3-db2ec84f4e61")


def normalized(value):
    return value.replace("\r\n", "\n").replace("\r", "\n")


def audit_response(content, rubric, source):
    try:
        evaluation = Evaluation.model_validate(json.loads(content, parse_float=Decimal))
    except ValidationError as error:
        return [{"type": "SCHEMA", "issues": [{"location": list(item["loc"]), "type": item["type"]}
                                                 for item in error.errors(include_input=False, include_url=False)]}]
    except ValueError:
        return [{"type": "JSON"}]
    issues = []
    trusted = {str(item["criterion_id"]): item for item in rubric}
    if {str(item.criterion_id) for item in evaluation.criteria} != set(trusted):
        issues.append({"type": "CRITERION_SET"})
    lines = source.splitlines(keepends=True)
    for item in evaluation.criteria:
        criterion = trusted.get(str(item.criterion_id))
        name = criterion["name"] if criterion else "Unknown criterion"
        if criterion and (item.max_marks != Decimal(str(criterion["max_marks"])) or item.awarded_marks > item.max_marks):
            issues.append({"type": "MARKS", "criterion": name})
        for evidence in item.evidence:
            region = source
            if evidence.line_start is not None:
                if evidence.line_end > len(lines):
                    issues.append({"type": "SOURCE_LINES", "criterion": name})
                    continue
                region = "".join(lines[evidence.line_start - 1:evidence.line_end])
            if evidence.excerpt is not None and evidence.excerpt not in region:
                issue = "SOURCE_EXCERPT_MISMATCH"
                if normalized(evidence.excerpt) in normalized(region):
                    issue = "SOURCE_NEWLINE_MISMATCH"
                elif normalized(evidence.excerpt) in normalized(source):
                    issue = "SOURCE_LINE_RANGE_MISMATCH"
                detail = {"type": issue, "criterion": name,
                          "line_start": evidence.line_start, "line_end": evidence.line_end}
                canonical_source = normalized(source)
                canonical_excerpt = normalized(evidence.excerpt)
                position = canonical_source.find(canonical_excerpt)
                if position >= 0:
                    detail["excerpt_actual_line_start"] = canonical_source[:position].count("\n") + 1
                    detail["excerpt_actual_line_end"] = detail["excerpt_actual_line_start"] + canonical_excerpt.count("\n")
                issues.append(detail)
    return issues


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--numbered", action="store_true")
    parser.add_argument("--run-id", type=UUID, default=RUN_ID)
    arguments = parser.parse_args()
    with SessionLocal() as db:
        run = db.get(LLMGradingRun, arguments.run_id)
        source = db.get(Submission, run.submission_id).source_code
        rubric = run.rubric_snapshot
        assignment = run.assignment_snapshot
        settings = LLMGradingSettings()
        if run.generation_config:
            settings = settings_for_snapshot(run.generation_config, settings)
        report = {
            "run_id": str(run.id), "model": settings.model, "temperature": settings.temperature,
            "source_crlf_count": source.count("\r\n"), "source_line_count": len(source.splitlines()),
            "saved_status": run.status, "saved_error_category": run.error_category,
            "criteria_count": len(rubric), "replay_requested": arguments.live,
            "numbered_source_candidate": arguments.numbered,
        }

    if arguments.live:
        original_builder = transport.build_opener

        class InspectingOpener:
            def __init__(self, opener):
                self.opener = opener

            def open(self, request, timeout):
                try:
                    return self.opener.open(request, timeout=timeout)
                except HTTPError as error:
                    try:
                        data = json.loads(error.read(65536))
                        provider_error = data.get("error", {})
                        code = provider_error.get("code")
                        if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", code):
                            report["provider_error_code"] = code
                    except (ValueError, TypeError, AttributeError):
                        pass
                    raise

        transport.build_opener = lambda *handlers: InspectingOpener(original_builder(*handlers))
        try:
            messages = build_prompt(assignment, rubric, source)
            if arguments.numbered:
                data = json.loads(messages[1]["content"])
                data["source_lines"] = [{"line": number, "text": line} for number, line in enumerate(source.splitlines(), 1)]
                messages[1]["content"] = json.dumps(data, ensure_ascii=True)
                messages[0]["content"] += (
                    "\nThe source_lines entries provide exact source line numbers. Use those numbers when citing a region. "
                    "An excerpt must be verbatim and entirely within its cited region. Prefer a single-line excerpt. "
                    "If a reliable line range cannot be supplied, set both endpoints to null and provide an exact source excerpt."
                )
            response = transport.create_provider(settings).generate(
                messages, schema=Evaluation.model_json_schema())
            report["usage"] = response.usage
            report["validation_issues"] = audit_response(response.content, rubric, source)
            try:
                validate_response(response.content, rubric, source, settings.max_response_bytes)
                report["original_source_validation"] = "PASSED"
            except ValidationFailure:
                report["original_source_validation"] = "FAILED"
            try:
                validate_response(response.content, rubric, normalized(source), settings.max_response_bytes)
                report["lf_source_validation"] = "PASSED"
            except ValidationFailure:
                report["lf_source_validation"] = "FAILED"
        except ProviderError as error:
            report.update(provider_category=error.category, http_status=error.http_status,
                          retry_after_seconds=error.retry_after_seconds)
        finally:
            transport.build_opener = original_builder

    filename = "product-grading-numbered-candidate.json" if arguments.numbered else "product-grading-diagnostic.json"
    if arguments.run_id != RUN_ID:
        filename = f"{str(arguments.run_id)[:8]}-{filename}"
    output = Path(__file__).with_name(filename)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
