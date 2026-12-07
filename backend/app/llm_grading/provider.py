"""One bounded, tool-free Chat Completions request behind a provider protocol.

Wire contract: https://developers.openai.com/api/docs/guides/structured-outputs
No SDK coupling, fallback models, raw response logging, or embedded credentials.
Retries are owned by the independent worker.
"""

from dataclasses import dataclass
import json
import math
import re
import socket
import time
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from app.llm_grading.config import LLMGradingSettings, validate_configuration
from app.llm_grading.errors import ProviderError


GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
_GEMINI_SCHEMA_FIELDS = {
    "type", "enum", "const", "properties", "required", "items", "additionalProperties", "anyOf",
}


def gemini_wire_schema(schema: dict) -> dict:
    """Build Gemini's structural wire schema. The local validator keeps all constraints."""
    definitions = schema.get("$defs", {})

    def expand(node, stack=()):
        if "$ref" in node:
            ref = node["$ref"]
            name = ref.removeprefix("#/$defs/") if isinstance(ref, str) else None
            if len(node) != 1 or name is None or ref != f"#/$defs/{name}" or name not in definitions or name in stack:
                raise ProviderError("PROVIDER_REQUEST", "Gemini grading schema has an unsupported reference.")
            return expand(definitions[name], (*stack, name))

        result = {key: value for key, value in node.items() if key in _GEMINI_SCHEMA_FIELDS}
        if "properties" in result:
            result["properties"] = {name: expand(value, stack) for name, value in result["properties"].items()}
        if "items" in result:
            result["items"] = expand(result["items"], stack)
        if isinstance(result.get("additionalProperties"), dict):
            result["additionalProperties"] = expand(result["additionalProperties"], stack)
        if "anyOf" in result:
            variants = [expand(branch, stack) for branch in result["anyOf"]]
            if len(variants) == 2 and variants[1] == {"type": "null"} and set(variants[0]) == {"type"}:
                result.pop("anyOf")
                result["type"] = [variants[0]["type"], "null"]
            else:
                result["anyOf"] = variants
        return result

    return expand(schema)


@dataclass(frozen=True)
class ProviderResponse:
    content: str
    request_id: str | None = None
    usage: dict | None = None


class GradingProvider(Protocol):
    def generate(self, messages: list[dict], *, schema: dict) -> ProviderResponse: ...


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never forward Authorization or student source to a redirected host.
        return None


def _request_id(value) -> str | None:
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", value) else None


def _usage(value) -> dict | None:
    if not isinstance(value, dict):
        return None
    result = {}
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        count = value.get(key)
        if type(count) is int and 0 <= count <= 10**9:
            result[key] = count
    # Preserve provider-supplied cost only. Never invent model prices.
    cost = value.get("cost")
    if type(cost) in (int, float) and math.isfinite(cost) and 0 <= cost <= 10**6:
        result["cost_estimate"] = cost
    return result or None


def _http_error(code: int) -> ProviderError:
    if code in {401, 403}:
        return ProviderError("PROVIDER_AUTHENTICATION", "LLM provider authentication failed.")
    if code == 429:
        return ProviderError("PROVIDER_RATE_LIMIT", "LLM provider rate limit was reached.", True)
    if code in {408, 504}:
        return ProviderError("PROVIDER_TIMEOUT", "LLM provider request timed out.", True)
    if code >= 500:
        return ProviderError("PROVIDER_UNAVAILABLE", "LLM provider is temporarily unavailable.", True)
    return ProviderError("PROVIDER_REQUEST", "LLM provider rejected the configured request.")


class OpenAICompatibleProvider:
    def __init__(self, settings: LLMGradingSettings):
        validate_configuration(settings)
        self.settings = settings

    def generate(self, messages: list[dict], *, schema: dict) -> ProviderResponse:
        settings = self.settings
        base_url = settings.base_url.rstrip("/")
        is_gemini = base_url == GEMINI_OPENAI_BASE_URL
        if is_gemini:
            schema = gemini_wire_schema(schema)
        payload = {
            "model": settings.model, "messages": messages,
            "max_completion_tokens": settings.max_output_tokens,
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "rubric_evaluation", "strict": True, "schema": schema,
            }},
            "n": 1, "stream": False,
        }
        if not is_gemini:
            payload["store"] = False
        if settings.temperature is not None:
            payload["temperature"] = settings.temperature
        request = Request(
            base_url + "/chat/completions",
            data=json.dumps(payload, ensure_ascii=True, allow_nan=False).encode("utf-8"),
            headers={"Authorization": "Bearer " + settings.api_key.get_secret_value(),
                     "Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        # JSON may escape a single Unicode codepoint into six ASCII characters.
        envelope_limit = settings.max_response_bytes * 8 + 65536
        deadline = time.monotonic() + settings.timeout_seconds
        try:
            with build_opener(_NoRedirect()).open(request, timeout=settings.timeout_seconds) as response:
                if response.status != 200:
                    raise _http_error(response.status)
                chunks = []
                count = 0
                reader = getattr(response, "read1", response.read)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise ProviderError("PROVIDER_TIMEOUT", "LLM provider request timed out.", True)
                    # urllib's timeout is otherwise per socket operation. Bound
                    # each read by the remaining wall-clock request budget.
                    connection_socket = getattr(getattr(getattr(response, "fp", None), "raw", None), "_sock", None)
                    if connection_socket is not None:
                        connection_socket.settimeout(remaining)
                    chunk = reader(min(16384, envelope_limit - count + 1))
                    if not chunk:
                        break
                    count += len(chunk)
                    if count > envelope_limit:
                        raise ProviderError("RESPONSE_TOO_LARGE", "LLM provider response exceeded the configured limit.")
                    chunks.append(chunk)
                if time.monotonic() > deadline:
                    raise ProviderError("PROVIDER_TIMEOUT", "LLM provider request timed out.", True)
                data = json.loads(b"".join(chunks).decode("utf-8"))
                header_id = response.headers.get("x-request-id")
        except HTTPError as exc:
            # Do not read the error body or attach an exception containing URLs.
            code = exc.code
            exc.close()
            raise _http_error(code) from None
        except (TimeoutError, socket.timeout):
            raise ProviderError("PROVIDER_TIMEOUT", "LLM provider request timed out.", True) from None
        except URLError as exc:
            if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                raise ProviderError("PROVIDER_TIMEOUT", "LLM provider request timed out.", True) from None
            raise ProviderError("PROVIDER_UNAVAILABLE", "LLM provider is temporarily unavailable.", True) from None
        except OSError:
            raise ProviderError("PROVIDER_UNAVAILABLE", "LLM provider is temporarily unavailable.", True) from None
        except (ValueError, TypeError, UnicodeError, RecursionError):
            raise ProviderError("PROVIDER_RESPONSE", "LLM provider returned an invalid response envelope.") from None
        try:
            if not isinstance(data, dict) or len(data["choices"]) != 1:
                raise ValueError("Invalid choices")
            choice = data["choices"][0]
            message = choice["message"]
            if message.get("refusal"):
                raise ProviderError("PROVIDER_REFUSAL", "LLM provider declined the grading request.")
            if message.get("tool_calls") or message.get("function_call"):
                raise ProviderError("PROVIDER_RESPONSE", "LLM provider returned an unsupported tool request.")
            if choice.get("finish_reason") != "stop":
                raise ProviderError("INCOMPLETE_RESPONSE", "LLM provider did not finish the grading response.")
            content = message["content"]
            if not isinstance(content, str):
                raise ValueError("Invalid content")
            if len(content) > settings.max_response_bytes or len(content.encode("utf-8")) > settings.max_response_bytes:
                raise ProviderError("RESPONSE_TOO_LARGE", "LLM provider response exceeded the configured limit.")
            credential = settings.api_key.get_secret_value()
            if credential in content:
                raise ProviderError("PROVIDER_RESPONSE", "LLM provider returned unsafe response content.")
            identifier = _request_id(header_id)
            if identifier and credential in identifier:
                identifier = None
            return ProviderResponse(content=content, request_id=identifier, usage=_usage(data.get("usage")))
        except (ValueError, KeyError, TypeError, IndexError, UnicodeError):
            raise ProviderError("PROVIDER_RESPONSE", "LLM provider returned an invalid response envelope.") from None


def create_provider(settings: LLMGradingSettings) -> GradingProvider:
    validate_configuration(settings)
    return OpenAICompatibleProvider(settings)
