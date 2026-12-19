"""Credential-safe operator checks; live probe is opt-in and uses synthetic code only."""

import argparse
import json
from pathlib import Path
import time

from dotenv import load_dotenv

from app.grading.errors import GradingError
from app.llm_grading.config import LLMGradingSettings, validate_configuration
from app.llm_grading.errors import ProviderError, ValidationFailure
from app.llm_grading.prompt import build_prompt
from app.llm_grading.provider import create_provider
from app.llm_grading.validation import Evaluation, validate_response


SOURCE = "int add(int a, int b) {\n    return a + b;\n}\n"
RUBRIC = [{"criterion_id": "c1c9389e-c486-4217-ad3c-1e137c2f73c6", "name": "Readability",
           "description": "Assess naming and clarity of this small addition function.", "max_marks": "5.00"}]


def check(settings: LLMGradingSettings, *, probe: bool = False, provider=None) -> dict:
    """Do not inspect the database, consume a queue, or echo secrets/provider payloads."""
    validate_configuration(settings)
    result = {"configuration": "valid", "provider": settings.provider, "model": settings.model,
              "live_probe": "not_requested", "student_data_sent": False}
    if not probe:
        return result
    started = time.monotonic()
    try:
        response = (provider or create_provider(settings)).generate(
            build_prompt({"title": "Synthetic diagnostic", "description": "Implement addition of two integers.",
                          "language": "CPP"}, RUBRIC, SOURCE), schema=Evaluation.model_json_schema())
        evaluation = validate_response(response.content, RUBRIC, SOURCE, settings.max_response_bytes)
        result.update(live_probe="passed", validated_criteria=len(evaluation.criteria))
    except (ProviderError, ValidationFailure) as error:
        # Only built-in safe failure messages; never print raw transport exceptions or output.
        result.update(live_probe="failed", category=error.category, message=error.safe_message)
    result["duration_ms"] = round((time.monotonic() - started) * 1000)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", action="store_true", help="Send one synthetic grading request (provider charges may apply); no retries")
    args = parser.parse_args()
    load_dotenv(Path(__file__).resolve().parents[3] / ".env")
    try:
        result = check(LLMGradingSettings(), probe=args.probe)
    except GradingError:
        result = {"configuration": "invalid", "message": "Check LLM_GRADING provider, model, API key, endpoint and request budget."}
    except Exception:
        # Pydantic and transport internals must not expose configuration values in a traceback.
        result = {"configuration": "unavailable", "message": "Diagnostic could not complete; check configuration and connectivity."}
    print(json.dumps(result, indent=2))
    return 0 if result.get("configuration") == "valid" and result.get("live_probe") != "failed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
