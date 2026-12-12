# LLM Rubric Grader

This milestone adds an independent, asynchronous rubric grader. The API records
a `QUEUED` run and returns HTTP 202. A separate Python worker claims runs through
PostgreSQL `FOR UPDATE SKIP LOCKED`, calls a configured instruction-following
model, validates every criterion and its evidence, and commits the complete
result atomically. Student code is never compiled or executed by this worker.

Objective test results, submission status, and final assignment grades remain
independent. A completed LLM run does not publish a grade. The separate final-grade
workflow requires an approved aggregation mapping, finalization, and explicit
release. Staff can inspect escalation cases through the human-review workflow.

## Diagnose before queueing student work

From the repository root, check configuration without making a provider request:

```powershell
$env:PYTHONPATH = 'backend'
& '.venv/Scripts/python.exe' -m app.llm_grading.diagnostics
```

Then verify the provider with one synthetic addition function and one readability
criterion (provider charges may apply):

```powershell
& '.venv/Scripts/python.exe' -m app.llm_grading.diagnostics --probe
```

The probe uses the real prompt, adapter, JSON schema, and evidence validator. It
does not read student submissions, claim queued jobs, write grades, retry, or
print credentials/raw model output. Exit code 0 with `live_probe: passed` means
the provider returned valid rubric evidence for this small example; it does not
establish grading accuracy, repeatability, database readiness, or worker health.
Configuration-only success does not establish provider connectivity.

If the provider requires credits, enable billing on that provider account or
configure a different provider with its own credential. A Hugging Face token
cannot authenticate to Gemini. Preserve exact model/endpoint pairing and rerun
the probe after changing configuration. Restart the API and worker after changing
environment settings. Existing queued runs retain configuration snapshots; do
not assume that changing the environment changes their selected model.

After a successful probe, start the independent worker below. In the instructor
workspace, open a submission, select **LLM rubric**, and queue an evaluation.
Inspect criterion scores, explanations, evidence locations, suggestions, and
run metadata. Provider failures must leave scores absent; never interpret a failed
run as a zero mark. Finalize and release only after reviewing the results and
the aggregation approval. Objective execution still requires its own worker.

## Database and processes

Run the migration from the repository root:

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m alembic upgrade head
```

Migration `c7d29e4f6a10` follows `b5e3a91c7d42`. It creates `llm_grading_runs` and
`llm_criterion_results`, with an active-run unique index per submission. Run UUIDs,
provider/model identifiers, prompt version, rubric hash/snapshots, timestamps,
attempt count, safe error category, provider request ID, request duration, and
available token usage are retained. Criterion records preserve names,
descriptions, maxima, awards, explanations, evidence, suggestions, and evidence
sufficiency. Rubric UUIDs are snapshots, so deleting or editing a rubric does not
change a historical result.

Source remains on the submission rather than being duplicated in every run. Its
SHA-256 is checked before the model request and again before committing results.
A source edit causes `SOURCE_CHANGED` and null scores; it requires a new run.
Assignment descriptions and constraints are snapshotted at enqueue time.

Start the existing FastAPI process and an independent LLM worker, both with the
same database, provider, and model configuration:

```powershell
# From backend, in a separate terminal:
..\.venv\Scripts\python.exe -m app.llm_grading.worker
# Process at most one queued run:
..\.venv\Scripts\python.exe -m app.llm_grading.worker --once
```

Neither process requires Docker for LLM grading. Existing objective-worker and
Docker deployment instructions still apply to objective grading.

## Provider configuration

Copy the LLM settings in [`.env.example`](../.env.example) into the ignored `.env`
or set process environment variables. Do not commit a real API key.

| Variable | Meaning |
| --- | --- |
| `LLM_GRADING_PROVIDER` | `openai_compatible`, the initial HTTP adapter |
| `LLM_GRADING_MODEL` | Exact identifier supported by the chosen endpoint; required, no fallback |
| `LLM_GRADING_API_KEY` | Provider credential, supplied only through operator configuration |
| `LLM_GRADING_BASE_URL` | Chat Completions compatible API root; defaults to `https://api.openai.com/v1` |
| `LLM_GRADING_TIMEOUT_SECONDS` | Request deadline; default 60 seconds |
| `LLM_GRADING_MAX_OUTPUT_TOKENS` | Maximum generated output tokens; default 4096 |
| `LLM_GRADING_TEMPERATURE` | Temperature; default 0; use `null` to omit for models that reject it |
| `LLM_GRADING_MAX_ATTEMPTS` | Total attempts for each transient-provider request; default 3 |
| `LLM_GRADING_VALIDATION_ATTEMPTS` | Total candidate responses allowed for malformed evidence; default 2 |
| `LLM_GRADING_RETRY_BASE_SECONDS` | Bounded exponential-backoff base; default 1 second |
| `LLM_GRADING_RETRY_MAX_DELAY_SECONDS` | Maximum permitted cooldown for one retry, default 86400 seconds |
| `LLM_GRADING_RETRY_MAX_ELAPSED_SECONDS` | Total run lifetime measured from enqueue, including quota waits, default 172800 seconds |
| `LLM_GRADING_MAX_RESPONSE_BYTES` | Accepted response-content limit; default 131072 bytes |
| `LLM_GRADING_MAX_SOURCE_BYTES` | Submission-source limit; default 65536 bytes |
| `LLM_GRADING_MAX_SNAPSHOT_BYTES` | Combined assignment/rubric limit; default 262144 bytes |
| `LLM_GRADING_MAX_CRITERIA` | Total assignment rubric count limit; default 50 |
| `LLM_GRADING_WORKER_POLL_SECONDS` | Queue poll interval; default 2 seconds |
| `LLM_GRADING_STALE_AFTER_SECONDS` | Abandoned-worker deadline; default 7200 seconds |

The endpoint must support the adapter's structured JSON request and selected
model's generation parameters. Use an explicit compatible model and endpoint;
the application never invents a model identifier or switches models after an
error. HTTPS endpoints are accepted; HTTP is limited to loopback addresses for
local providers. Endpoint credentials, query strings, fragments, and redirects
are rejected. Missing or incompatible configuration yields a safe HTTP 503 when
enqueueing. Historical reads do not require provider credentials.

The adapter uses the provider's [Structured Outputs wire contract](https://developers.openai.com/api/docs/guides/structured-outputs).
The Google Gemini OpenAI-compatible endpoint rejects the `store` field, so the
adapter omits it for that endpoint. Gemini requests therefore carry no explicit
non-storage instruction through this field. Omission does not guarantee zero
data retention. Other OpenAI-compatible endpoints still receive `store: false`.
Compatibility, model access, retention settings, and scoring quality must be
verified for the deployment's chosen endpoint. Structured-output support alone
does not establish grading reliability.

Provider authentication failures fail immediately. Timeouts, rate limiting, and
temporary unavailability receive bounded retries. Structured-output failures
receive a separate bounded response retry. Attempts are capped, and a provider
failure never produces a zero-mark student result. Token usage is recorded when
available; a cost is retained only when reported, with no invented price table.

Groq HTTP 400 responses with the explicit `json_validate_failed` code use the
bounded provider retry scheduler. Their HTTP status, safe error category,
request ID, and bounded-response hash are retained in attempt evidence. Other
HTTP 400 request failures terminate the run.

### Durable retry scheduling

HTTP 429 is recorded as a provider failure. The scheduler uses the greater of
`Retry-After` and exponential backoff. It accepts seconds and HTTP-date values.
A delayed run stays `QUEUED` with `next_attempt_at` and keeps its original UUID,
snapshots and request counters. Workers claim it after its due time, including
after a process restart. Waiting releases the database transaction and worker claim.

`LLM_GRADING_MAX_ATTEMPTS` caps provider requests per validation candidate.
`LLM_GRADING_VALIDATION_ATTEMPTS` caps invalid response replacements. Their
product caps all provider requests for a run, including interrupted attempts.
The maximum cooldown and total lifetime provide additional bounds. A cooldown
beyond either configured bound ends the run with a provider failure.

Each request has a persisted attempt number, start/completion time, outcome,
safe failure category/message, HTTP status, request ID, supplied token counts,
quota snapshot and response hash when available. Original failed attempt records
remain available after a later successful retry. Unreported usage remains unknown.

Provider headers supply remaining request/token counts and reset durations.
Snapshots describe the observation time, and external account usage can change
the remaining quota. Workers sharing an endpoint and credential share a persisted
cooldown. Separate credentials in one provider organization require account-level
coordination because their organizational quota may be shared. The tracker also
observes supplied reset durations when a remaining count reaches zero. Groq
documents these remaining counts and reset durations in its response headers.
[Groq rate-limit documentation](https://console.groq.com/docs/rate-limits).

The API exposes `failure_kind` as `PROVIDER`, `GRADING` or `SYSTEM`, together with
`attempts`, `next_attempt_at`, `retry_deadline_at`, and `quota_snapshot`.
Provider failures and invalid grading evidence keep their separate categories.

## Rubric rules and scoring

Only `LLM` criteria for the target assignment are sent to the model. All rubric
configuration is validated, including finite positive maxima/weights and valid
evaluation types. At least one applicable LLM criterion is required. `TEST`
criteria remain with objective grading. Any `HYBRID` criterion rejects enqueue
with HTTP 422: the project has not defined a split between objective correctness
and subjective marks. A future milestone must define that split, its denominator,
and its relationship to `weight` before HYBRID grading can be supported.

The instructor's criterion maximum determines the score scale. The existing
`weight` is preserved in the snapshot for audit, but is not applied as a second
multiplier. This milestone uses:

```text
llm_raw_score     = sum(validated awarded_marks)
llm_maximum_score = sum(trusted maximum marks of applicable LLM criteria)
llm_percentage    = llm_raw_score / llm_maximum_score * 100
```

The percentage is stored to four decimal places. Failed or unfinished runs have
null score fields. The backend rejects invalid marks, missing/duplicate/unknown
criteria, and fabricated maxima; it does not clamp, infer, or fabricate results.
Model explanations do not establish functional correctness.

## Protected API

Use an authenticated user JWT from the existing login flow. The assignment owner,
an assigned TA, or an ADMIN can enqueue and inspect runs. The service rechecks
the current database identity, role, and assignment scope. Students cannot
trigger grading or inspect these private results. Other instructors and
unassigned TAs receive the existing out-of-scope response. Every route verifies
the assignment/submission/run relationship.

```text
POST /assignments/{assignment_id}/submissions/{submission_id}/grade/llm
GET  /assignments/{assignment_id}/submissions/{submission_id}/llm-grading-runs/latest
GET  /assignments/{assignment_id}/submissions/{submission_id}/llm-grading-runs/{run_id}
```

POST takes an empty JSON object. Caller-supplied criteria, scores, provider
settings, model identifiers, and other extra fields are rejected.

```powershell
$headers = @{ Authorization = "Bearer $accessToken" }
$base = "http://127.0.0.1:8000/assignments/$assignmentId/submissions/$submissionId"
$run = Invoke-RestMethod -Method Post -Uri "$base/grade/llm" `
    -Headers $headers -ContentType 'application/json' -Body '{}'
Invoke-RestMethod -Uri "$base/llm-grading-runs/$($run.id)" -Headers $headers
Invoke-RestMethod -Uri "$base/llm-grading-runs/latest" -Headers $headers
```

An accepted run includes these fields (other audit fields are omitted here):

```json
{
  "id": "8a345aa8-512b-49b5-b1d4-1bd3feb013e1",
  "status": "QUEUED",
  "validated_criterion_count": 0,
  "llm_raw_score": null,
  "llm_maximum_score": null,
  "llm_percentage": null,
  "results": []
}
```

A completed single-criterion example has `status: "COMPLETED"`,
`llm_raw_score: "3.50"`, `llm_maximum_score: "5.00"`, and
`llm_percentage: "70.0000"`, with the validated criterion in `results`.
Pydantic serializes decimal scores as decimal strings in the API; model output
must use numeric JSON values. `latest` returns the most recently queued attempt,
including a failed attempt. Query the earlier run UUID to retrieve an earlier
success. Automatic retries retain their run UUID. A manual request after a failed
run creates a new UUID and preserves the failed history. A manual request matching
a completed ordinary run returns that completed run. Its identity includes source,
rubric, assignment context, prompt version, provider/model and generation settings.
Experiment repetitions have distinct run identities. Concurrent active requests
for one submission receive HTTP 409.

## Prompt and structured response

The dedicated prompt version, `llm-rubric-v2`, is exported as `PROMPT_VERSION` from
[prompt.py](../backend/app/llm_grading/prompt.py) and persisted per run. Trusted system
instructions contain the assignment context and rubric snapshot. A distinct user
message carries JSON-encoded source and numbered source lines as explicitly
untrusted data. Queued `llm-rubric-v1` runs and controlled experiments use their
original prompt version.

The Pydantic model `Evaluation` in `validation.py` is the canonical model-output
schema. Inspect its complete JSON schema without a provider request:

```powershell
# From backend:
..\.venv\Scripts\python.exe -c "import json; from app.llm_grading.validation import Evaluation; print(json.dumps(Evaluation.model_json_schema(), indent=2))"
```

Example model response for one supplied criterion:

```json
{
  "criteria": [{
    "criterion_id": "bd5e0e85-ed1f-4be2-a1f7-0570c412cb43",
    "awarded_marks": 3.5,
    "max_marks": 5,
    "explanation": "The short implementation is readable but provides little decomposition.",
    "evidence": [{
      "kind": "DIRECT",
      "line_start": 1,
      "line_end": 1,
      "excerpt": "int main()",
      "description": "The sole function is main."
    }],
    "suggestions": ["Extract helpers when the implementation grows."],
    "evidence_sufficient": true
  }]
}
```

All fields are required, including explicit `null` for unused evidence location
fields. Evidence kinds distinguish `DIRECT`, `INTERPRETATION`, and `MISSING`.
Direct excerpts must occur in the submission and in any claimed line range.
Evidence comparison treats CRLF, LF, and bare CR as equivalent newlines while
preserving the submitted source, source hash, other whitespace, and code contents.
Line ranges must be ordered and within the actual source. Global-property
interpretation can use an explanation without a forced single-line citation.
Insufficient evidence must be represented explicitly rather than fabricated.
No file-path field is accepted. Unexpected fields, model-generated totals,
non-numeric/bool/non-finite marks, overprecision, and oversized responses are
rejected. Text/list limits bound stored evidence and suggestions.

## Adversarial handling and remaining limits

Comments, identifiers, strings, documentation, and all other source content have
the same untrusted status. The prompt tells the model to ignore embedded
instructions, grade only demonstrated implementation, separate strengths from
weaknesses and unsupported claims, and evaluate every supplied criterion
independently. Injection-like text records safe rule identifiers rather than
student text and never automatically changes a score. The request exposes no
tools, browser, reference solution, test data, or unrelated student information.
Provider credentials are transport-only, never prompt data. Raw provider bodies,
prompts, and source are excluded from application logs and safe API errors.

Role separation and output validation reduce prompt-injection risk, but cannot
prove a model ignored every persuasive comment or accurately interpreted code.
Backend evidence checks establish locations, not semantic support. A model may
produce plausible but unreliable scores, valid low marks, or an incorrect
interpretation. Providers also receive the submitted code and assignment/rubric
context; deployment must select a provider suitable for that data. This task does
not evaluate live model quality or guarantee determinism from temperature zero.

A worker records interruptions as `WORKER_INTERRUPTED`. Abrupt process death or
an unavailable database can leave `RUNNING` until its stale deadline. Recovery
records an interrupted request and requeues the same run while its persisted
attempt and lifetime budgets allow. Exhausted runs fail with null scores.
Ownership tokens fence a recovered worker's later writes. The stale deadline
must exceed the full bounded in-process request/retry
budget, which configuration validation enforces. API/worker configurations must
agree on model/provider and prompt version; mismatches fail without a score.

## Verification

Actual commands, results, changed files, and remaining limitations are recorded in
the [implementation verification report](llm-grader-verification.md).

The ordinary test suite never depends on a paid provider call:

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m pytest
..\.venv\Scripts\python.exe -m pytest tests/test_llm_provider.py tests/test_llm_validation.py tests/test_llm_api.py tests/test_llm_worker.py
..\.venv\Scripts\python.exe -m compileall -q app tests alembic
git diff --check
```

Real PostgreSQL tests use committed fresh UUID rows and delete only those rows.
Use a migrated test database with an empty LLM queue and no competing workers:

```powershell
$env:LLM_GRADING_INTEGRATION_TESTS = '1'
# Optional explicit URL; otherwise the root .env DATABASE_URL is read:
# $env:LLM_GRADING_TEST_DATABASE_URL = '<test PostgreSQL URL>'
..\.venv\Scripts\python.exe -m pytest tests/test_llm_integration.py
Remove-Item Env:LLM_GRADING_INTEGRATION_TESTS
```

These integration tests verify actual migrated PostgreSQL tables, the active-run
partial index, concurrent enqueue, concurrent/locked-row claiming, persistence,
snapshots, and stale recovery, while mocking the external model. Existing
authentication and objective PostgreSQL tests retain their own opt-in variables;
real Docker regression tests still need `EXECUTION_DOCKER_TESTS=1` and the
hardened execution environment. Test outcomes and exact executed commands belong
in the implementation verification report; skipped infrastructure tests are not
live-provider evidence.

The next research milestone should measure repeated independent model grades
against instructor/TA annotations and objective outcomes, preserving every
attempt, then define reliability metrics and calibration. Confidence-based
decisions, HYBRID semantics, feedback release, and aggregation need explicit
policies before implementation.
