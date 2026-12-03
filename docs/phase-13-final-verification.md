# Phase 13 final verification

## Implemented policy and verified behavior

| Phase | Behavior | Verification |
|---|---|---|
| 13A | Deterministic feedback from the immutable percentage and approved objective aggregate counts. LLM-only results have no objective summary. | Local builder, feedback, and disclosure tests. |
| 13B | Authorized release of an explicit final grade by the assignment owner or an administrator. Release and the `SUBMITTED` → `GRADED` transition commit atomically. An authorized identical retry returns the original release. | PostgreSQL service and HTTP tests, direct SQL constraints, rollback, and concurrent release and grading lifecycle tests. |
| 13C | Only the authenticated owning student can retrieve a committed release. Output includes assignment and submission identities, a two-decimal percentage, deterministic feedback, and optional objective aggregate counts. Missing, foreign, unreleased, and invalid-snapshot responses use the same 404 body. | Real application sign-in and bearer authentication through FastAPI's in-process client on PostgreSQL. Local role, validation, and disclosure regressions. |
| 13D | PostgreSQL persistence, historical eligibility, assignment-first locking, concurrency, and student transaction visibility. | Disposable PostgreSQL database at `c81b27e5d904`. The tests use synthetic grading data. |

Finalization revalidates explicit selected runs, grading configuration and mapping, and admissible evidence. Final grades and releases are immutable and unique per submission. Release checks current authorization and applicable review outcomes. Active grading, unresolved or adverse applicable reviews, and invalid evidence block release. Grade correction, supersession, and revocation are outside the approved policy. A committed release preserves the accepted historical grade and private audit snapshot. The student response allowlist excludes hidden-test data, execution output, private rubric details, LLM text and evidence, review internals, grading-run IDs, and release actor information.

The Phase 13D.4 defect occurred when LLM enqueue committed first and left the submission `SUBMITTED`. Waiting finalization could accept older completed evidence while the new LLM run remained `QUEUED`. The fix uses the same active-work check as release, for both graders, before inserting a new final grade under the assignment lock. The existing authorized idempotency and conflict checks retain precedence. The final regression covers queued and running work for both sources, isolation by submission, terminal-run and historical retry eligibility, rollback, and both enqueue orderings. See [the detailed concurrency and fix record](phase-13d4-postgres-release-concurrency-verification.md).

## Synthetic end-to-end HTTP demonstration

Fixtures create isolated users, a C++ assignment and submission, a 40/60 approved mapping, and controlled grading evidence. The evidence and candidate services confirm sufficiency and calculate `40% × 50% + 60% × 80% = 68.00`. An authenticated instructor finalizes and releases through HTTP. An owning student sees a 404 before release, then receives the complete response. Another student receives the same 404 body after release. These tests use fixture evidence and do not execute student C++ or call a live LLM provider.

The route prefix is `/assignments/{assignment_id}/submissions/{submission_id}`. IDs and tokens below are placeholders.

```http
POST /final-grade/release
Authorization: Bearer <owner-token>
Content-Type: application/json

{"final_grade_id":"<final-grade-id>"}

HTTP/1.1 200 OK
Cache-Control: no-store

{"id":"<release-id>","final_grade_id":"<final-grade-id>","assignment_id":"<assignment-id>","submission_id":"<submission-id>","released_by_id":"<owner-id>","released_at":"<timestamp>","release_policy_version":"<version>","feedback_policy_version":"<version>"}
```

```http
GET /released-grade
Authorization: Bearer <owning-student-token>

HTTP/1.1 200 OK
Cache-Control: no-store
X-Content-Type-Options: nosniff

{"assignment_id":"<assignment-id>","submission_id":"<submission-id>","final_percentage":"68.00","feedback":"Final grade: 68.00%.","objective_summary":{"total_tests":2,"passed_tests":1,"failed_tests":1,"summary":"Automated tests: 1 passed, 1 failed out of 2."}}
```

Unreleased, foreign, missing, cross-assignment, and invalid-snapshot cases return `404 {"detail":"Released grade not found"}`.

## Reproduction commands

### Normal backend suite

Use a PowerShell process with the project virtual environment. The flags below disable every suite opt-in; the application test URL is in-memory SQLite. The project's pytest configuration reports skip reasons.

```powershell
Set-Location 'D:\grading-system-main\backend'
$flags = 'AUTH_INTEGRATION_TESTS','OBJECTIVE_GRADING_INTEGRATION_TESTS','LLM_GRADING_INTEGRATION_TESTS','RELIABILITY_INTEGRATION_TESTS','EXECUTION_DOCKER_TESTS','PHASE12B_WORKER_CONCURRENCY_TESTS','PHASE12C_FINAL_GRADE_TESTS','PHASE13D_RELEASE_POSTGRES_TESTS','PHASE13D_RELEASE_CONCURRENCY_TESTS'
foreach ($flag in $flags) { Set-Item "Env:$flag" '0' }
$locals = 'AUTH_TEST_DATABASE_URL','OBJECTIVE_GRADING_TEST_DATABASE_URL','LLM_GRADING_TEST_DATABASE_URL','RELIABILITY_TEST_DATABASE_URL','PHASE12B_TEST_DATABASE_URL','PHASE13D_RELEASE_TEST_DATABASE_URL','PYTEST_ADDOPTS','RELIABILITY_EXPORT_EXAMPLE_DIR'
foreach ($name in $locals) { Remove-Item "Env:$name" -ErrorAction SilentlyContinue }
$env:DATABASE_URL = 'sqlite+pysqlite:///:memory:'
& 'D:\grading-system-main\.venv\Scripts\python.exe' -B -m pytest -q
```

### PostgreSQL integration and concurrency selections

The preflight checks for workers, authenticates from the root `.env`, verifies the actual database identity and exact revision, and checks for active LLM work and experiments. The credential-bearing URL is captured without console output. All URLs are set explicitly to avoid the older suites' fallback to the root application database. Cleanup in the older integration suites targets their fresh UUIDs. The guarded concurrency modules retain synthetic fixtures.

```powershell
Set-Location 'D:\grading-system-main\backend'
$workers = Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.Name -notmatch '^(powershell|pwsh|cmd)\.exe$' -and $_.CommandLine -match '(?i)app\.(grading|llm_grading)\.worker|(?:grading|llm_grading)[\\/]worker\.py|objective[_-]worker|llm[_-]worker' }
if ($workers) { $workers | Select-Object ProcessId,Name; throw 'Grading worker detected' }
$containers = @(docker ps --format '{{.Names}}')
if ($LASTEXITCODE -ne 0 -or $containers.Count -ne 1 -or $containers[0] -ne 'grading-postgres') { throw 'Unexpected Docker container inventory' }
$python = 'D:\grading-system-main\.venv\Scripts\python.exe'
$env:DATABASE_URL = 'sqlite+pysqlite:///:memory:'
Remove-Item Env:PYTEST_ADDOPTS,Env:RELIABILITY_EXPORT_EXAMPLE_DIR -ErrorAction SilentlyContinue
$env:EXECUTION_DOCKER_TESTS = '0'
$preflight = @'
from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
import sys
try:
    url = make_url(dotenv_values("../.env")["DATABASE_URL"]).set(database="grading_concurrency_test")
    if url.get_backend_name() != "postgresql":
        raise ValueError()
    engine = create_engine(url, connect_args={"connect_timeout": 5, "options": "-c default_transaction_read_only=on -c statement_timeout=5000"})
    with engine.connect() as db:
        if db.execute(text("SELECT current_database(), version_num FROM alembic_version")).all() != [("grading_concurrency_test", "c81b27e5d904")]:
            raise ValueError()
        if db.scalar(text("SELECT count(*) FROM llm_grading_runs WHERE status IN ('QUEUED', 'RUNNING')")):
            raise ValueError()
        if db.scalar(text("SELECT count(*) FROM grading_experiments WHERE status='RUNNING'")):
            raise ValueError()
    print(url.render_as_string(hide_password=False))
except Exception as error:
    print("Disposable PostgreSQL safety preflight failed: " + type(error).__name__, file=sys.stderr)
    raise SystemExit(1)

'@
$testUrl = $preflight | & $python -B -
if ($LASTEXITCODE -ne 0 -or -not $testUrl) { throw 'Database safety preflight failed' }
$urls = 'AUTH_TEST_DATABASE_URL','OBJECTIVE_GRADING_TEST_DATABASE_URL','LLM_GRADING_TEST_DATABASE_URL','RELIABILITY_TEST_DATABASE_URL','PHASE12B_TEST_DATABASE_URL','PHASE13D_RELEASE_TEST_DATABASE_URL'
$flags = 'AUTH_INTEGRATION_TESTS','OBJECTIVE_GRADING_INTEGRATION_TESTS','LLM_GRADING_INTEGRATION_TESTS','RELIABILITY_INTEGRATION_TESTS','PHASE12B_WORKER_CONCURRENCY_TESTS','PHASE12C_FINAL_GRADE_TESTS','PHASE13D_RELEASE_POSTGRES_TESTS','PHASE13D_RELEASE_CONCURRENCY_TESTS'
foreach ($name in $urls) { Set-Item "Env:$name" $testUrl }
foreach ($name in $flags) { Set-Item "Env:$name" '1' }
$hadFailure = $false
function Invoke-Verification($module, $selection) {
    Write-Output $module
    $pytestParams = @('-q','-s','--tb=short',$module)
    if ($selection) { $pytestParams += @('-k',$selection) }
    & $python -B -m pytest @pytestParams
    if ($LASTEXITCODE -ne 0) { $script:hadFailure = $true }
}
try {
    Invoke-Verification 'tests/test_auth_integration.py'
    Invoke-Verification 'tests/test_objective_integration.py'
    Invoke-Verification 'tests/test_llm_integration.py' 'concurrent_llm_enqueue or partial_unique_index'
    Invoke-Verification 'tests/test_reliability_integration.py' 'concurrent_experiment_start or human_versions_adjudication or concurrent_human_annotations'
    Invoke-Verification 'tests/test_worker_completion_concurrency.py'
    Invoke-Verification 'tests/test_final_grade_postgres.py'
    Invoke-Verification 'tests/test_grade_release_postgres.py'
    Invoke-Verification 'tests/test_grade_release_api_postgres.py'
    Invoke-Verification 'tests/test_grade_release_concurrency.py'
} finally {
    foreach ($name in ($urls + $flags)) { Remove-Item "Env:$name" -ErrorAction SilentlyContinue }
}
if ($hadFailure) { throw 'A PostgreSQL verification module failed' }
```

### Source compilation, startup, and migration head

This compiles source in memory, uses an in-process FastAPI lifespan with SQLite configuration, compares the ORM table registrations to the inspected PostgreSQL public tables other than `alembic_version`, and generates OpenAPI without starting a persistent server.

```powershell
Set-Location 'D:\grading-system-main\backend'
$env:DATABASE_URL = 'sqlite+pysqlite:///:memory:'
$source = @'
from pathlib import Path
from fastapi.testclient import TestClient
from app.database import Base, engine
from app.main import app
files = sorted({*Path(".").glob("*.py"), *(path for directory in ("app", "alembic", "tests", "evaluation", "execution") for path in Path(directory).rglob("*.py"))})
for path in files:
    compile(path.read_bytes(), str(path), "exec")
assert engine.url.get_backend_name() == "sqlite"
expected_tables = set(["adversarial_cases","assignment_ta_memberships","assignments","auth_sessions","escalation_audit_events","escalation_cases","escalation_review_events","escalation_review_submissions","experiment_attempts","experiment_submissions","final_grades","grade_aggregation_approvals","grade_releases","grading_experiments","human_criterion_results","human_evaluations","llm_criterion_results","llm_grading_runs","objective_grading_runs","objective_test_results","reference_solutions","rubrics","submissions","test_cases","users"])
assert set(Base.metadata.tables) == expected_tables, (sorted(expected_tables-Base.metadata.tables.keys()), sorted(Base.metadata.tables.keys()-expected_tables))
base = "/assignments/{assignment_id}/submissions/{submission_id}"
expected_routes = {base + "/final-grade/": {"get", "post"}, base + "/final-grade/release": {"post"}, base + "/released-grade": {"get"}}
with TestClient(app) as client:
    assert client.get("/").status_code == 200
    response = client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    for path, methods in expected_routes.items():
        assert methods <= schema["paths"][path].keys()
    assert "StudentReleasedGradeResponse" in schema["components"]["schemas"]
print(f"Compiled {len(files)} Python files; {len(expected_tables)} ORM tables match public schema; startup and OpenAPI verified; {len(schema['paths'])} OpenAPI paths")
'@
$source | & 'D:\grading-system-main\.venv\Scripts\python.exe' -B -
if ($LASTEXITCODE -ne 0) { throw 'Application verification failed' }
& 'D:\grading-system-main\.venv\Scripts\python.exe' -B -m alembic heads
```

## Safety limits and remaining practical tests

- Keep global LLM claim, global stale recovery, and the four reliability worker-loop cases on a separately authorized clean database and queue. Scoped LLM PostgreSQL completion and failure were exercised in Phase 13D with deterministic synthetic evidence.
- Run real C++ execution and the POSIX no-follow checks on an isolated Linux Docker worker with the approved execution image. Run a controlled live-provider smoke test with test credentials and non-sensitive synthetic submissions under separate authorization.
- Demonstrate authenticated finalization, release, and student retrieval against a separately authorized staging service. Rehearse backup, schema upgrade, and post-upgrade verification there before any original-database change. This checkpoint performs no deployment or migration.

## Final results

The normal suite collected **992 tests** and finished in **63.35 seconds** with **838 passed, 154 skipped, 0 failed, 0 errors, and 0 deselected**. The 154 skips were expected: 124 PostgreSQL opt-in cases, 26 real Docker cases (23 execution and 3 objective), and 4 Linux/POSIX no-follow cases. No live provider opt-in was enabled. The normal suite also ran the local evidence integration and all four active-work finalization cases.

| PostgreSQL module | Passed | Failed | Errors | Skipped | Deselected |
|---|---:|---:|---:|---:|---:|
| `test_auth_integration.py` | 3 | 0 | 0 | 0 | 0 |
| `test_objective_integration.py` | 5 | 0 | 0 | 3 | 0 |
| `test_llm_integration.py` | 3 | 0 | 0 | 0 | 4 |
| `test_reliability_integration.py` | 3 | 0 | 0 | 0 | 4 |
| `test_worker_completion_concurrency.py` | 15 | 0 | 0 | 0 | 0 |
| `test_final_grade_postgres.py` | 20 | 0 | 0 | 0 | 0 |
| `test_grade_release_postgres.py` | 17 | 0 | 0 | 0 | 0 |
| `test_grade_release_api_postgres.py` | 6 | 0 | 0 | 0 | 0 |
| `test_grade_release_concurrency.py` | 44 | 0 | 0 | 0 | 0 |

The deselected LLM tests cover worker exact-once claim and result persistence, skipping a locked queue row, rubric snapshot survival through the worker loop, and stale worker recovery. The deselected reliability tests cover repetitions, provider failures, changed rubrics, and in-flight cancellation. These eight are blocked on this populated database because they invoke global claim, worker-loop, or stale-recovery paths. The safe LLM selection verified concurrent enqueue and the PostgreSQL partial unique index. The safe reliability selection verified experiment start, immutable human annotation and adjudication, and concurrent human annotation.

The worker, finalization, and release concurrency modules observed 15, 14, and 41 PostgreSQL `transactionid` waits respectively. No lock wait timed out and no deadlock was observed. For the original defect, backend 732 waited on LLM enqueue backend 733 and then returned `409 ACTIVE_GRADING_WORK`. With finalization first, objective and LLM enqueues received 409. Independent reader backends 732 and 734 saw 404 while writer 733 held uncommitted writes, then both saw the complete response after commit. Both still saw 404 in the rollback scenario.

Startup verification compiled **169 Python files**, matched all **25 ORM tables** to the migrated public schema excluding the Alembic bookkeeping table, and generated **47 OpenAPI paths**. It verified GET and POST for finalization, POST for release, and GET for student retrieval. Alembic reported only `c81b27e5d904 (head)`.

## Database comparison

The baseline matched the preceding checkpoint. No grading worker was detected before writes. All connections were authenticated with credentials read from the root `.env`. Live names and revisions were checked, and only the disposable target received fixture writes.

| Actual database | Revision before and after | Assignments | Submissions | Objective runs | LLM runs | Final grades | Releases |
|---|---|---:|---:|---:|---:|---:|---:|
| `grading_db` | `e8f4a6c2b901` | 1 → 1 | 2 → 2 | 3 → 3 | 0 → 0 | Absent | Absent |
| `grading_test` | `b7d1c9a4e6f2` | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 | Absent | Absent |
| `grading_concurrency_test` | `c81b27e5d904` | 493 → 606 | 497 → 610 | 340 → 419 | 213 → 264 | 296 → 380 | 134 → 178 |

All public table counts matched in the protected databases. Other changed disposable public table counts follow. The remaining public counts matched.

| Table | Before | After |
|---|---:|---:|
| `assignment_ta_memberships` | 10 | 12 |
| `auth_sessions` | 57 | 69 |
| `escalation_audit_events` | 57 | 72 |
| `escalation_cases` | 92 | 115 |
| `escalation_review_events` | 287 | 358 |
| `escalation_review_submissions` | 69 | 86 |
| `grade_aggregation_approvals` | 557 | 682 |
| `llm_criterion_results` | 202 | 248 |
| `objective_test_results` | 360 | 442 |
| `rubrics` | 526 | 642 |
| `test_cases` | 335 | 408 |
| `users` | 60 | 69 |

The pre-existing active-job comparison covered the seven queued objective runs and the running objective run `5c7a1298-02fb-4d9d-b2f5-bc789bff9fcc`. Every run ID, status, submission and full-row/result fingerprint matched. The disposable database had no active LLM runs before or after.

**Phase 13D.5 and Phase 13 verification are complete within the exercised scope.** No new defect was reproduced. The original database was neither migrated nor used for fixtures. The clean-queue, Linux Docker, live-provider, and staging checks above remain pending.


