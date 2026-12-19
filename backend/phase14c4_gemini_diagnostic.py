"""Reconstruct the failed synthetic request. Sending it requires explicit --send."""

import argparse
import hashlib
import html
import json
import re
import sys
from pathlib import Path
from urllib.error import HTTPError

from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.llm_grading import provider
from app.llm_grading.config import LLMGradingSettings
from app.llm_grading.errors import ProviderError, ValidationFailure
from app.llm_grading.prompt import build_prompt
from app.llm_grading.validation import Evaluation, validate_response
from phase14c4_llm_smoke import BASE_URL, DATABASE, MODEL, PROVIDER, REVISION, SOURCE, TITLE


RUN_ID = "7834fc64-e5d8-40df-ba15-a06d7c13673e"
LATEST_RUN_ID = "24f45d87-0288-4768-b4c1-3d216d1c8713"
SUBMISSION_ID = "1bc76d92-4aee-4b34-b2f6-6a14c3df8032"


def snapshot(run_id=RUN_ID):
    url = make_url(dotenv_values("../.env")["DATABASE_URL"]).set(database=DATABASE)
    engine = create_engine(url, connect_args={
        "connect_timeout": 5, "options": "-c default_transaction_read_only=on -c statement_timeout=5000",
    })
    with engine.connect() as db:
        identity = db.execute(text("SELECT current_database(), version_num FROM alembic_version")).all()
        if identity != [(DATABASE, REVISION)]:
            raise SystemExit("Unexpected database or revision")
        row = db.execute(text("""
            SELECT r.status, r.provider, r.model, r.prompt_version, r.request_duration_ms,
                   r.attempt_count, r.validated_criterion_count, r.error_category,
                   r.llm_raw_score, r.llm_maximum_score, r.llm_percentage,
                   r.token_usage IS NOT NULL AS usage_present,
                   r.provider_request_id IS NOT NULL AS request_id_present,
                   (SELECT count(*) FROM llm_criterion_results c WHERE c.run_id=r.id) AS result_count,
                   r.generation_config, r.assignment_snapshot, r.rubric_snapshot,
                   r.source_sha256, s.source_code, a.title
            FROM llm_grading_runs r
            JOIN submissions s ON s.id=r.submission_id AND s.assignment_id=r.assignment_id
            JOIN assignments a ON a.id=r.assignment_id
            WHERE r.id=:run AND r.submission_id=:submission
        """), {"run": run_id, "submission": SUBMISSION_ID}).mappings().one()
    if (row["source_code"], row["title"], row["status"], row["provider"], row["model"], row["prompt_version"]) != (
        SOURCE, TITLE, "FAILED", PROVIDER, MODEL, "llm-rubric-v1",
    ) or row["source_sha256"] != hashlib.sha256(SOURCE.encode()).hexdigest():
        raise SystemExit("Run does not match the original synthetic fixture")
    frozen = dict(row["generation_config"])
    if ("api_key" in frozen or frozen["provider"] != PROVIDER or frozen["model"] != MODEL
            or frozen["base_url"] != BASE_URL or frozen["max_attempts"] != 1 or frozen["validation_attempts"] != 1):
        raise SystemExit("Unexpected frozen provider configuration")
    frozen.pop("schema_version")
    return row, frozen


ERROR_LIMIT = 16384
ENDPOINT = BASE_URL.rstrip("/") + "/chat/completions"


def safe_text(message, settings):
    message = html.unescape(message)
    message = message.replace(settings.api_key.get_secret_value(), "[REDACTED]")
    message = re.sub(r"https?://[^\s<>]+|AIza[\w-]+", "[REDACTED]", message, flags=re.I)
    message = re.sub(r"""(?i)(?:bearer\s+|(?:api[_ -]?key|authorization|x-goog-api-key)["']?\s*[:=]\s*["']?)[^\s"',;<>]+""",
                     "[REDACTED]", message)
    message = re.sub(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", " ", message)
    return " ".join(message.split())[:1200]


def print_safe_error(error, settings):
    print(f"HTTP {error.code}")
    content_type = error.headers.get("Content-Type", "") if error.headers else ""
    content_length = error.headers.get("Content-Length", "") if error.headers else ""
    print(f"Response content type: {safe_text(content_type, settings) or '(missing)'}")
    try:
        with error:
            body = error.read(ERROR_LIMIT + 1)
    except OSError:
        print("Response body size and text unavailable after a read failure.")
        return
    if re.fullmatch(r"[0-9]{1,18}", content_length):
        print(f"Declared Content-Length: {content_length} bytes")
    truncated = len(body) > ERROR_LIMIT
    print(f"Response body size: {'at least ' if truncated else ''}{len(body)} bytes")
    if not body:
        return
    message = body[:ERROR_LIMIT].decode("utf-8", errors="replace")
    # Remove a partial final word when a credential or URL could span the cutoff.
    if truncated:
        message = re.sub(r"\S+\Z", "", message)
    try:
        decoded = json.loads(message)
        details = decoded.get("error") if isinstance(decoded, dict) else None
    except ValueError:
        details = None
    if isinstance(details, dict):
        status = details.get("status")
        if isinstance(status, str) and re.fullmatch(r"[A-Z_]{1,64}", status):
            print(f"Provider status: {safe_text(status, settings)}")
        if isinstance(details.get("message"), str):
            message = details["message"]
    print(f"Sanitized response text: {safe_text(message, settings) or '(empty after sanitization)'}")


def normalize_schema(schema):
    definitions = schema["$defs"]

    def expand(node, stack=()):
        if isinstance(node, list):
            return [expand(item, stack) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            ref = node["$ref"]
            name = ref.removeprefix("#/$defs/")
            if len(node) != 1 or ref != f"#/$defs/{name}" or name not in definitions or name in stack:
                raise ValueError("Unsupported schema reference")
            return expand(definitions[name], (*stack, name))
        result = {k: expand(v, stack) for k, v in node.items()
                  if k not in {"$defs", "minLength", "maxLength"} and (k, v) != ("format", "uuid")}
        variants = result.get("anyOf", [])
        if len(variants) == 2 and variants[1] == {"type": "null"} and "type" in variants[0]:
            nonnull = variants[0]
            result.pop("anyOf")
            result.update(nonnull, type=[nonnull["type"], "null"])
        return result

    return expand(schema)


def load_control(path):
    if path == "-":
        raw = sys.stdin.buffer.read(65537)
    else:
        with Path(path).open("rb") as stream:
            raw = stream.read(65537)
    if len(raw) > 65536:
        raise SystemExit("Control body exceeds 64 KiB")
    body = json.loads(raw.decode("utf-8-sig"))
    if (not isinstance(body, dict) or body.get("model") != MODEL
            or not isinstance(body.get("messages"), list)
            or body.get("stream", False) is not False
            or body.get("response_format", {}).get("type") != "json_schema"
            or body["response_format"].get("json_schema", {}).get("strict") is not True):
        raise SystemExit("Control must be the original non-streaming strict JSON-schema request for this model")
    return raw.removeprefix(b"\xef\xbb\xbf")


class ObservedResponse:
    def __init__(self, response, settings):
        self.response = response
        self.bytes_read = 0
        self.complete = False
        content_type = response.headers.get("Content-Type", "")
        print(f"Response content type: {safe_text(content_type, settings) or '(missing)'}")

    def __getattr__(self, name):
        return getattr(self.response, name)

    def __enter__(self):
        self.response.__enter__()
        return self

    def __exit__(self, *exc):
        try:
            return self.response.__exit__(*exc)
        finally:
            print(f"Response body size: {'' if self.complete else 'at least '}{self.bytes_read} bytes")

    def read1(self, size):
        chunk = getattr(self.response, "read1", self.response.read)(size)
        self.bytes_read += len(chunk)
        self.complete = not chunk
        return chunk


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("A", "B", "C", "D", "E"), required=True)
    parser.add_argument("--control-body", help="Original request-body JSON file, or - for stdin")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--payload", action="store_true", help="Print only the synthetic request body offline")
    mode.add_argument("--send", action="store_true", help="Send exactly one diagnostic request")
    args = parser.parse_args()
    if (args.mode == "A") != (args.control_body is not None):
        parser.error("Mode A requires --control-body. Other modes reconstruct the synthetic fixture.")
    if args.mode == "A" and args.payload:
        parser.error("The operator-supplied control body is never printed")
    control = load_control(args.control_body) if args.mode == "A" else None
    row, frozen = snapshot(LATEST_RUN_ID if args.mode in {"D", "E"} else RUN_ID)
    if not (args.send or args.payload):
        private_fields = {"generation_config", "assignment_snapshot", "rubric_snapshot", "source_sha256",
                          "source_code", "title"}
        print(json.dumps({k: v for k, v in row.items() if k not in private_fields}, default=str))
        print(json.dumps({k: frozen[k] for k in ("base_url", "max_output_tokens", "temperature",
                                                "max_attempts", "validation_attempts")}))
    settings = LLMGradingSettings(**frozen) if args.send else LLMGradingSettings(**frozen, api_key="offline-only")
    messages = build_prompt(row["assignment_snapshot"], row["rubric_snapshot"], SOURCE)
    schema = Evaluation.model_json_schema()
    if args.mode == "E":
        messages[0]["content"] += (
            "\n\nReturn one JSON object with exactly the structure below. Every field marked required "
            "must be present, including nullable fields, and additional fields are forbidden. "
            "The trusted criterion IDs and maximum marks are in the specification above. "
            "Do not copy values from the schema as evidence.\n"
            + json.dumps(schema, ensure_ascii=True, separators=(",", ":"))
        )
    original_opener = provider.build_opener

    class DiagnosticOpener:
        def __init__(self, handlers):
            self.handlers = handlers

        def open(self, request, *, timeout):
            if request.full_url != ENDPOINT:
                raise SystemExit("Unexpected provider endpoint")
            print(f"Request URL: {ENDPOINT}", file=sys.stderr)
            if control is not None:
                request.data = control
            elif args.mode in {"B", "C", "E"}:
                body = json.loads(request.data)
                if args.mode == "E":
                    body["response_format"] = {"type": "json_object"}
                else:
                    for field in ("n", "stream", "store", "temperature"):
                        body.pop(field, None)
                    body["response_format"]["json_schema"]["schema"] = (
                        normalize_schema(schema) if args.mode == "C" else schema
                    )
                request.data = json.dumps(body, ensure_ascii=True, allow_nan=False).encode("utf-8")
            if not args.send:
                if args.payload:
                    print(request.data.decode("utf-8"))
                else:
                    body = json.loads(request.data)
                    print(f"Offline mode {args.mode}: {len(request.data)} bytes, fields={sorted(body)}")
                raise SystemExit(0)
            try:
                response = original_opener(*self.handlers).open(request, timeout=timeout)
            except HTTPError as error:
                print_safe_error(error, settings)
                raise SystemExit(1) from None
            print(f"HTTP {response.status}")
            return ObservedResponse(response, settings)

    provider.build_opener = lambda *handlers: DiagnosticOpener(handlers)
    try:
        response = provider.OpenAICompatibleProvider(settings).generate(messages, schema=schema)
        if control is not None:
            json.loads(response.content)
            print("Control returned a valid JSON body in the production response envelope.")
        else:
            result = validate_response(response.content, row["rubric_snapshot"], SOURCE, settings.max_response_bytes)
            criterion, = result.criteria
            direct = sum(item.kind == "DIRECT" for item in criterion.evidence)
            print(f"Score: {criterion.awarded_marks}/{criterion.max_marks}; "
                  f"source evidence validation passed; direct items={direct}; "
                  f"evidence sufficient={criterion.evidence_sufficient}")
    except ProviderError as error:
        raise SystemExit(f"Adapter category: {error.category}") from None
    except ValidationFailure:
        raise SystemExit("HTTP response failed local grading validation. No response text was printed.") from None
    finally:
        provider.build_opener = original_opener


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"Diagnostic stopped ({type(error).__name__}); raw details suppressed.", file=sys.stderr)
        raise SystemExit(1) from None
