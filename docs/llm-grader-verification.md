# LLM grader implementation and verification

Verified on 2026-11-02 using the repository `.venv` on Windows and the configured
PostgreSQL 16.15 database. No live model request or paid API call was made.

## Delivered architecture

The authenticated API authorizes assignment staff, locks the submission, snapshots
the assignment and applicable instructor rubric, persists a queued run, and returns
HTTP 202. The independent `app.llm_grading.worker` process claims queued rows using
PostgreSQL `FOR UPDATE SKIP LOCKED`, releases its transaction before provider I/O,
and validates structured responses against the trusted snapshots and source.
Complete criterion results and backend-calculated totals commit atomically.

Claim UUIDs fence recovered workers. Interrupted, invalid, and unavailable runs
fail with null scores. Source hashes are verified before provider I/O and before
results commit. A manually requested new attempt has its own UUID; previous
successful results remain available. Objective scoring and submission status are
untouched by LLM grading. Confidence decisions, escalation, automated repeated
grading, and final aggregation are not implemented.

The initial provider is a standard-library HTTP adapter for an explicitly chosen
Chat Completions compatible endpoint/model. It requests strict JSON-schema output,
has no tools, rejects redirects, bounds response sizes and request duration, and
classifies errors without storing raw bodies. Transient requests and invalid
structured responses have separate bounded retry budgets.

## Migration and checks

Commands below ran from `E:\VIT\SEM-VII\grading-system\backend` unless stated
otherwise. Their results are actual runs, not proposed verification steps.

```powershell
..\.venv\Scripts\python.exe -m alembic upgrade head
..\.venv\Scripts\python.exe -m alembic current
..\.venv\Scripts\python.exe -m alembic check
..\.venv\Scripts\python.exe -m compileall -q app tests alembic
..\.venv\Scripts\python.exe -m app.llm_grading.worker --help
```

- Upgrade succeeded on real PostgreSQL, from `b5e3a91c7d42` to `c7d29e4f6a10`.
- Current revision: `c7d29e4f6a10 (head)`.
- Alembic schema check: `No new upgrade operations detected.`
- Python compilation and worker CLI import/help: exit code 0.
- `git diff --check` from the repository root passed. New files were additionally
  checked individually using `git diff --no-index --check -- /dev/null <path>`;
  there were no whitespace errors. Git emitted normal Windows LF/CRLF notices.

## Final regression run

```powershell
$env:AUTH_INTEGRATION_TESTS='1'
$env:OBJECTIVE_GRADING_INTEGRATION_TESTS='1'
$env:LLM_GRADING_INTEGRATION_TESTS='1'
..\.venv\Scripts\python.exe -m pytest -q
```

**501 passed, 30 skipped, 1 warning in 52.39 seconds.** This includes the complete
existing regression suite, the new LLM suite, and actual PostgreSQL persistence,
authentication, authorization, objective-worker, and LLM-worker tests.

The 30 skips comprise 23 existing Docker execution integration cases, three real
Docker objective grading cases, and four Linux/POSIX artifact checks. A suitable
Docker/Linux execution environment was unavailable; those skips do not establish
live sandbox execution. The one warning is the existing Starlette/httpx test-client
deprecation. It does not indicate a failed test.

Additional focused runs:

```powershell
..\.venv\Scripts\python.exe -m pytest tests/test_llm_provider.py tests/test_llm_validation.py tests/test_llm_api.py tests/test_llm_worker.py -q
```

Final LLM unit/API/worker run: **156 passed, 1 warning in 36.23 seconds**.
Every provider call in this run was mocked. Combined with the seven actual
PostgreSQL LLM integration cases below, 163 LLM-specific cases passed.

| Command after the environment assignments above | Actual result |
| --- | --- |
| `..\.venv\Scripts\python.exe -m pytest tests/test_llm_integration.py -q` | 7 passed; real PostgreSQL, mocked model |
| `..\.venv\Scripts\python.exe -m pytest tests/test_auth_integration.py tests/test_objective_integration.py -q` | 8 passed, 3 Docker cases skipped |
| `..\.venv\Scripts\python.exe -m pytest tests/test_llm_worker.py -q` | 19 passed; SQLite persistence and mocked provider |
| `..\.venv\Scripts\python.exe -m pytest tests/test_llm_api.py -q --tb=short` | 48 passed; authenticated HTTP/service regressions |
| `..\.venv\Scripts\python.exe -m pytest tests/test_llm_provider.py -q` | 42 passed; mocked HTTP transport/configuration |

Provider/validation tests check valid and multiple criteria, malformed JSON,
missing/duplicate/unknown criteria, negative/excessive/non-numeric marks, fabricated
maxima, evidence omissions, invalid lines/excerpts, unexpected fields, text limits,
unsafe Unicode, provider credential echoes, failures, and request deadlines.
Adversarial examples exercise comments, strings, role markers, and rubric
manipulation. They establish role separation and backend validation under mocks;
they do not measure an actual model's resistance to prompt injection.

Worker/API/PostgreSQL tests cover undefined HYBRID configuration, no applicable
criteria, source/rubric edits, concurrent requests, the real partial unique index,
locked-row skipping, single ownership, interruption/recovery, stale-owner fencing,
database rollback, retry exhaustion, role/assignment restrictions, student privacy,
history, logging privacy, and objective-grading regression.

## Files

Modified:

- `.env.example` — operator-only LLM settings, with blank model/key placeholders.
- `README.md` — link to the LLM grader guide.
- `backend/app/main.py` — register the independent router.
- `backend/app/models/__init__.py` — register the new ORM models for Alembic.

Created:

- `backend/alembic/versions/c7d29e4f6a10_llm_rubric_grading.py`.
- `backend/app/llm_grading/__init__.py`.
- `backend/app/llm_grading/config.py` — bounded environment configuration.
- `backend/app/llm_grading/errors.py` — safe provider/validation error contracts.
- `backend/app/llm_grading/provider.py` — extensible protocol and initial adapter.
- `backend/app/llm_grading/prompt.py` — `llm-rubric-v1` and safe adversarial indicators.
- `backend/app/llm_grading/validation.py` — canonical Pydantic response/evidence schema.
- `backend/app/llm_grading/worker.py` — independent claim/evaluate/persist/recover loop.
- `backend/app/models/llm_grading.py` — run and criterion-result audit records.
- `backend/app/routers/llm_grading.py` — asynchronous enqueue and staff-only reads.
- `backend/app/schemas/llm_grading.py` — caller and safe API response contracts.
- `backend/app/services/llm_grading_service.py` — authorization and snapshot validation.
- `backend/tests/test_llm_api.py`.
- `backend/tests/test_llm_integration.py`.
- `backend/tests/test_llm_provider.py`.
- `backend/tests/test_llm_validation.py`.
- `backend/tests/test_llm_worker.py`.
- `docs/llm-grader.md` — complete setup, API examples, schema, scoring, and limits.
- `docs/llm-grader-verification.md` — this handoff and actual verification results.

## Usage, scoring, and remaining research work

The [LLM grader guide](llm-grader.md) contains exact provider environment settings,
worker launch commands, request/response examples, the structured response schema,
permissions, prompt-injection defenses, and recovery behavior. Configure an actual
supported model and API key before launching the worker; no model was silently
selected or live provider configured during implementation.

The endpoints are:

```text
POST /assignments/{assignment_id}/submissions/{submission_id}/grade/llm
GET  /assignments/{assignment_id}/submissions/{submission_id}/llm-grading-runs/latest
GET  /assignments/{assignment_id}/submissions/{submission_id}/llm-grading-runs/{run_id}
```

POST accepts `{}` and an existing user Bearer token. It rejects caller overrides.
Only the owner instructor, assigned TA, or ADMIN may trigger/read runs. Students
cannot access private evidence. The prompt version is `llm-rubric-v1`; the canonical
model-output schema is `Evaluation.model_json_schema()` in `validation.py`.

`llm_raw_score = sum(validated awarded_marks)`;
`llm_maximum_score = sum(trusted LLM max_marks)`;
`llm_percentage = llm_raw_score / llm_maximum_score * 100`.
The percentage is rounded to four decimal places. Existing criterion weights are
retained for audit, without an additional multiplier. HYBRID requires a future
explicit allocation policy and is rejected. Totals are never accepted from a model.

Role separation, no tools, source-bound evidence, and strict score validation limit
the effect of malicious student content. They cannot prove that a model ignored
every instruction-like comment or that cited code supports its interpretation.
Live provider compatibility, semantic reliability, and grading bias remain
unevaluated. Temperature zero is not a determinism guarantee. Provider retention
and data handling must suit the submitted source. API/worker generation settings
must be kept consistent operationally; audit records preserve model, provider,
prompt, rubric, and source hashes, rather than a complete generation-config snapshot.

Full source is retained only on the submission, with a digest in each run. If an
operator changes a completed submission's source, full historical replay needs
the original source retained elsewhere; historical criterion evidence stays intact.
Abrupt death can leave a running job until its bounded stale recovery deadline.

Recommended next milestone: measure repeated independent grades against expert
annotations and objective outcomes, preserving each attempt and reporting
agreement/error metrics. Define confidence, HYBRID allocation, feedback release,
and final aggregation policies before implementing decisions based on them.
