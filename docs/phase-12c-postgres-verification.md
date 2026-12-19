# Phase 12C PostgreSQL verification

## Safety and scope

The additive migration `f12c9a73b5e1` has parent `d21a6c8f4b30` and was
applied only to the explicitly authorized disposable database
`grading_concurrency_test`. The protected databases remain at their prior
revisions. Do not change the target database in the commands below.

The opt-in tests create synthetic rows in the disposable database. They do not
delete fixtures; successful final-grade records are immutable and remain
persisted. Re-running the tests adds more synthetic rows. No live LLM provider
calls are made. Keep `EXECUTION_DOCKER_TESTS` unset so real Docker execution
tests remain disabled.

## PowerShell setup

Run from `D:\grading-system-main\backend`. The connection string is derived
from the root `.env`, changing only the database name. The command assigns it
to an environment variable and does not print the credential-bearing URL.
It does not modify `.env`.

```powershell
Set-Location 'D:\grading-system-main\backend'
$python = '..\.venv\Scripts\python.exe'
$env:PHASE12B_TEST_DATABASE_URL = (& $python -c "from dotenv import dotenv_values; from sqlalchemy.engine import make_url; print(make_url(dotenv_values('../.env')['DATABASE_URL']).set(database='grading_concurrency_test').render_as_string(hide_password=False))").Trim()
$env:OBJECTIVE_GRADING_TEST_DATABASE_URL = $env:PHASE12B_TEST_DATABASE_URL
$env:LLM_GRADING_TEST_DATABASE_URL = $env:PHASE12B_TEST_DATABASE_URL
$env:PHASE12B_WORKER_CONCURRENCY_TESTS = '1'
$env:PHASE12C_FINAL_GRADE_TESTS = '1'
Remove-Item Env:EXECUTION_DOCKER_TESTS -ErrorAction SilentlyContinue
```

The fixture rejects non-PostgreSQL URLs and any database other than
`grading_concurrency_test`. It checks `current_database()` on every connection
and requires Alembic revision `f12c9a73b5e1` before test fixtures are written.
Connection, statement, lock, and threaded-test waits are bounded.

## PostgreSQL finalization and worker concurrency

```powershell
& $python -m pytest -q -s tests\test_final_grade_postgres.py tests\test_worker_completion_concurrency.py
```

This runs persisted objective-only, LLM-only, combined, zero, and maximum grade
cases; API authorization and unreleased-grade disclosure checks; evidence,
configuration, and review eligibility checks; persistence constraints and
immutability; rollback and idempotency; plus finalization races against
configuration changes, competing requests, worker completion, escalation,
review transitions, run enqueue, and mapping reapproval. Concurrency cases use
independent sessions and record backend PIDs and PostgreSQL lock-wait evidence.

## Objective and LLM PostgreSQL integration regressions

```powershell
$env:OBJECTIVE_GRADING_INTEGRATION_TESTS = '1'
$env:LLM_GRADING_INTEGRATION_TESTS = '1'
& $python -m pytest -q -rs tests\test_objective_integration.py tests\test_llm_integration.py
```

The real Docker execution cases require `EXECUTION_DOCKER_TESTS=1`; leave it
unset for this verification. The tests use synthetic evaluations and do not
call a live LLM provider.

## Verification snapshot

The completed verification produced:

- Phase 12C plus Phase 12B PostgreSQL concurrency tests: **35 passed**.
- Focused local Phase 10–12C regression selection: **355 passed**.
- Objective and LLM PostgreSQL integrations: **12 passed, 3 skipped**. The
  three skips are real Docker execution tests, intentionally disabled.
- Alembic reported `f12c9a73b5e1` as the sole head. Offline SQL generation from
  `d21a6c8f4b30` to `f12c9a73b5e1` succeeded and contained the final-grade
  table, `NUMERIC(5,2)` grade column, and immutability trigger.
- Lock tests observed distinct PostgreSQL backend PIDs and actual
  `transactionid` lock waits; no deadlocks were observed.

Final read-only checks confirmed:

| Database | Revision | Final-grade rows | Other relevant counts |
|---|---|---:|---|
| `grading_db` | `e8f4a6c2b901` | Table absent | 1 assignment, 2 submissions, 3 objective runs, 0 LLM runs |
| `grading_test` | `b7d1c9a4e6f2` | Table absent | 0 assignments, submissions, objective runs, LLM runs, or escalation cases |
| `grading_concurrency_test` | `f12c9a73b5e1` | 57 | 222 assignments, 226 submissions, 151 objective runs, 93 LLM runs, 265 mapping approvals, 27 escalation cases, 16 review submissions, 69 review events |

The disposable-database totals include pre-existing fixtures and synthetic
rows from the PostgreSQL verification runs. Eight objective runs were queued
and zero LLM runs were queued/running at the final count; the queued objective
runs are synthetic enqueue/concurrency fixtures. Protected database revisions
and relevant counts matched their pre-migration baselines.
