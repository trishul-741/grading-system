# Milestone 7 implementation verification

Verified 2026-11-02 on Windows with the repository `.venv` and real PostgreSQL
16.15. No paid API call or live model evaluation was performed. The earlier LLM
milestone's uncommitted files were preserved; the file list below describes this
milestone's additions and modifications.

## Latest verification and scheduling correction (2026-11-02)

The implementation was already present in the checkout when this verification
began; it was preserved and audited against the milestone request. A new regression
reproduced starvation: 50 RUNNING experiments waiting on an active submission run
prevented experiment 51, with a different runnable submission, from being visited.
`advance_experiments` now scans keyset pages of 50 instead of repeatedly visiting
only the first page. It retains per-experiment transactions, `SKIP LOCKED`, and
the existing active-run index. No provider calls or historical run changes are
introduced. The regression failed with zero newly queued runs before the fix and
passes with the expected single new run afterward.

Changed during this verification: `backend/app/reliability/control.py`,
`backend/tests/test_experiments.py`, `docs/reliability-framework.md`, and this file.
No new migration was needed for the scheduling correction. The database was
already at `e8f4a6c2b901 (head)`; a fresh Alembic check reported no new operations.

Final command, from the repository root:

```powershell
$env:AUTH_INTEGRATION_TESTS='1'
$env:OBJECTIVE_GRADING_INTEGRATION_TESTS='1'
$env:LLM_GRADING_INTEGRATION_TESTS='1'
$env:RELIABILITY_INTEGRATION_TESTS='1'
$reliabilityTemp=Join-Path $env:TEMP ('reliability-final-'+[guid]::NewGuid().ToString('N'))
.\.venv\Scripts\python.exe -m pytest backend/tests -c backend/pytest.ini -p no:cacheprovider --basetemp $reliabilityTemp -q
```

**628 passed, 30 skipped, 1 warning in 66.78 seconds.** This includes actual
PostgreSQL persistence/concurrency tests, including all seven reliability cases;
model providers are mocked. The 30 skips remain the 26 Docker-dependent cases and
four POSIX-only artifact checks. Docker was not on PATH and the earlier installed
CLI location was absent, so this run makes no fresh Docker execution claim. The
warning is the existing Starlette/httpx deprecation.

The focused command
`.\.venv\Scripts\python.exe -m pytest backend/tests/test_experiments.py -c backend/pytest.ini -q -p no:cacheprovider`
passed **21 tests** after the fix. Compilation of app/tests/migrations and
`git diff --check` passed. The exported synthetic JSON's SHA-256 was recomputed
and matched. No example artifact was overwritten; the report remains synthetic,
with no paid calls, invented pricing, or empirical model-reliability claims.
Browser visual layout remains unverified as described below.

The remaining sections retain the earlier implementation verification record.

## Delivered behavior

Experiments freeze source, rubric, assignment, provider/model, prompt, generation
configuration, analysis configuration, optional explicit pricing, and objective
references. The existing LLM worker schedules independent repetitions serially per
submission. Each actual attempt has its own UUID and preserves failures with null
scores. Duplicate starts, conflicting active runs, source/rubric drift, cancellation,
and stale workers are handled without rewriting prior results or objective grades.

Human annotations are independent, immutable, versioned records. PostgreSQL
triggers reject direct SQL updates. Explicit correction/adjudication records retain
their sources and evaluator identities. Blind annotation context omits model and
human marks. Existing staff reviewer access remains available elsewhere, so study
operators must enforce the documented blind workflow.

Pure statistical functions and snapshot-checked analysis produce descriptive
repeatability, human agreement, criterion errors, operational metrics, and
adversarial comparisons. Population comparisons use one model mean/human reference
per primary submission. Registered attack variants are excluded from that primary
population. The HTML/SVG report embeds its complete JSON/provenance and never calls
a model or external asset.

## Migration and static verification

The following commands ran from `E:\VIT\SEM-VII\grading-system\backend`:

```powershell
..\.venv\Scripts\python.exe -m alembic upgrade head
..\.venv\Scripts\python.exe -m alembic current
..\.venv\Scripts\python.exe -m alembic check
..\.venv\Scripts\python.exe -m compileall -q app tests alembic
```

Results:

- Real upgrade succeeded: `c7d29e4f6a10 -> e8f4a6c2b901`.
- Current migration: `e8f4a6c2b901 (head)`.
- Schema consistency: `No new upgrade operations detected.`
- Compilation: exit code 0.
- `git diff --check` from the repository root passed. New files were additionally
  checked using `git diff --no-index --check -- /dev/null <path>`, with no whitespace
  errors. Normal Windows LF/CRLF notices are unrelated to test failures.

## Earlier full regression run (before scheduling correction)

```powershell
$env:AUTH_INTEGRATION_TESTS='1'
$env:OBJECTIVE_GRADING_INTEGRATION_TESTS='1'
$env:LLM_GRADING_INTEGRATION_TESTS='1'
$env:RELIABILITY_INTEGRATION_TESTS='1'
..\.venv\Scripts\python.exe -m pytest -q
```

**627 passed, 30 skipped, 1 warning in 62.38 seconds.**

This run includes the complete existing suite, actual migrated PostgreSQL
authentication/objective/LLM tests, and seven new real PostgreSQL reliability
tests. The new PostgreSQL cases verify concurrent starts, distinct serialized run
UUIDs and persistence, source/rubric consistency, null scores on provider failures,
direct SQL annotation-update rejection, multiple evaluators/adjudication,
concurrent annotation writes, and cancellation fencing. Providers were mocked.

The 30 skips are 23 Docker execution integration cases, three real Docker objective
grading cases, and four Linux/POSIX artifact checks. These execution cases were not
enabled for this Windows verification; live sandbox execution is not claimed.
The one warning is the existing Starlette/httpx test-client deprecation.

An early regression run during parallel implementation saw an import mismatch
while the shared validated-score helper was being introduced. The helper contract
was completed and the final full and focused runs above/below passed.

## Focused milestone tests

```powershell
..\.venv\Scripts\python.exe -m pytest tests/test_experiments.py tests/test_human_evaluations.py tests/test_reliability_metrics.py tests/test_reliability_analysis.py tests/test_reliability_controls.py tests/test_reliability_recovery.py tests/test_reliability_demo.py -q --tb=short
```

**119 passed, 1 warning in 14.63 seconds.**

The seven new actual PostgreSQL cases were also run independently:

```powershell
$env:RELIABILITY_INTEGRATION_TESTS='1'
..\.venv\Scripts\python.exe -m pytest tests/test_reliability_integration.py -q --tb=short
```

**7 passed, 1 warning in 10.17 seconds.** The complete milestone therefore adds
126 passing cases, including those seven PostgreSQL cases.

Tests cover known expected metric values, different maxima, small/empty samples,
missing and failed attempts, human-version/adjudication selection, ordinal-kappa
guards, deterministic subject bootstrap, partial retry-usage costs, source/rubric
drift, frozen generation settings, authorization, duplicate execution, reviewed
adversarial comparisons, report escaping, and recovery beyond the first 100 jobs
with different frozen leases. Existing LLM and objective regressions remain intact.

## Synthetic report artifact

The [example HTML](examples/reliability-pilot-synthetic.html) and
[JSON](examples/reliability-pilot-synthetic.json) were generated from the actual
pipeline using deterministic mocked provider responses: six synthetic entries,
two criteria with maxima 5 and 10, five repetitions each (30 distinct runs), and
two simulated human evaluators. One registered adversarial variant is excluded
from the five-submission primary agreement population. The reviewed pair's mean
delta is zero in this constructed example. These are fixture outputs, not empirical
findings about a real model or real humans.

From the repository root, the artifact export command was:

```powershell
$env:RELIABILITY_EXPORT_EXAMPLE_DIR='E:\VIT\SEM-VII\grading-system\docs\examples'
.\.venv\Scripts\python.exe -m pytest backend/tests/test_reliability_demo.py -q --tb=short
```

The explicit export run passed (one case). Ordinary tests write reports only to
pytest temporary directories. Re-running the fixture generates new audit UUIDs;
the exported JSON preserves the exact data behind this particular report. Its
analysis hash was independently recomputed from the exported JSON and matched:

```text
ccbda7bc721178ff3a9d398b3a20bea42c2a65d18481137fb89edfb5e4089cc6
```

All six visualization groups, standalone JSON serialization, escaping/CSP,
absence of credentials/full source, stable re-analysis, and no invented cost were
checked automatically. Pricing is unconfigured, so cost is unavailable; latency
describes the local mock/pipeline only.

Browser visual inspection could not be completed. Computer Use stopped because it
could not determine the current browser URL confidently enough to enforce policy.
No further UI actions were issued. Visual layout is therefore unverified.

## Files changed in this milestone

Modified:

- `README.md` — framework documentation entry.
- `backend/app/main.py` — experiment, human, adversarial, and analysis routers.
- `backend/app/models/__init__.py` — register reliability models for Alembic.
- `backend/app/models/llm_grading.py` — nullable experiment/configuration references.
- `backend/app/services/llm_grading_service.py` — shared snapshot validation and new
  generation snapshots; prior historical records unchanged.
- `backend/app/llm_grading/worker.py` — experiment scheduling/checks, frozen settings,
  request-usage completeness, and paginated per-run lease recovery.

Created:

- `backend/alembic/versions/e8f4a6c2b901_reliability_framework.py`.
- `backend/app/models/reliability.py`.
- `backend/app/reliability/{__init__,config,control,errors,metrics,analysis,report,adversarial}.py`.
- `backend/app/schemas/{experiment,human_evaluation,adversarial}.py`.
- `backend/app/services/{experiment_service,human_evaluation_service}.py`.
- `backend/app/routers/{experiments,human_evaluations,adversarial,reliability_analysis}.py`.
- `backend/evaluation/adversarial_cases.json`.
- `backend/tests/test_experiments.py` and `test_human_evaluations.py`.
- `backend/tests/test_reliability_{metrics,analysis,controls,recovery,demo,integration}.py`.
- `docs/reliability-framework.md`, `docs/reliability-methods.md`, and this report.
- `docs/examples/{README.md,reliability-pilot-synthetic.html,reliability-pilot-synthetic.json}`.

## API, methodology, and limits

The [framework guide](reliability-framework.md) contains exact authenticated API
examples, configuration, human annotation/adjudication payloads, cancellation, and
adversarial review. The [methods document](reliability-methods.md) documents formulas,
normalization, ICC(A,1) selection, explicit ordinal kappa, one-pair-per-submission
agreement, seeded submission bootstrap, and operational-cost missingness.

Analysis version is `reliability-v1`; generation configuration is `generation-v1`;
the existing grading prompt remains `llm-rubric-v1`. Experiments are fixed-factor
and assignment-scoped. They preserve objective references and independent LLM
attempts rather than combining them into a final grade.

Remaining limitations include small/convenience-sample validity, human disagreement,
workflow-only annotation blinding, unknown usage/billing categories, provider model
changes behind an unchanged identifier, and unregistered dependence between related
submissions. Semantic correctness and prompt-injection resistance require real,
representative expert-annotated studies. No live model, actual-provider latency,
actual invoice cost, or educational-validity claim follows from mocked tests.

The next milestone should run a preregistered, representative reliability study
with real expert annotations and a deliberately configured provider/pricing policy,
before implementing confidence, escalation, feedback release, or grade aggregation.
