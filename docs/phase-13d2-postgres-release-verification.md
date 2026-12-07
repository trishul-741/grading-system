# Phase 13D.2 PostgreSQL release verification

The suite uses only `grading_concurrency_test` at revision `c81b27e5d904`. It verifies the URL backend and database name, then checks `current_database()` and the live Alembic revision before handing out the session factory. The shared factory checks the database name on every connection and session and bounds connection, statement, and lock waits. Legacy Phase 12B and 12C tests accept exactly `f12c9a73b5e1` and `c81b27e5d904`.

Check the local process and container inventory for grading workers before enabling the suite. Stop if a grading worker is active. The tests add synthetic assignments, submissions, grading evidence, final grades, reviews, and releases. Objective fixture helpers claim their own fresh run IDs, LLM fixture helpers set up a claim for their own fresh run IDs, and fake executor and provider objects guard against external work. Active-work blockers are staged in the release transaction and rolled back so they leave no extra active jobs.

## PowerShell reproduction

Run from the project checkout. The connection URL is captured in a process environment variable without displaying it. The database must already have the release schema.

```powershell
Set-Location 'D:\grading-system-main\backend'
$python = '..\.venv\Scripts\python.exe'
$env:PHASE13D_RELEASE_TEST_DATABASE_URL = (& $python -B -c "from dotenv import dotenv_values; from sqlalchemy.engine import make_url; print(make_url(dotenv_values('../.env')['DATABASE_URL']).set(database='grading_concurrency_test').render_as_string(hide_password=False))").Trim()
$env:PHASE13D_RELEASE_POSTGRES_TESTS = '1'
Remove-Item Env:EXECUTION_DOCKER_TESTS -ErrorAction SilentlyContinue
try {
    & $python -B -m pytest -q -s --tb=short tests/test_grade_release_postgres.py
    $releaseTestExit = $LASTEXITCODE
} finally {
    Remove-Item Env:PHASE13D_RELEASE_TEST_DATABASE_URL,Env:PHASE13D_RELEASE_POSTGRES_TESTS -ErrorAction SilentlyContinue
}
if ($releaseTestExit -ne 0) { throw "PostgreSQL release tests exited with $releaseTestExit" }

& $python -B -m pytest -q --tb=short tests/test_grade_release_service.py tests/test_student_feedback_service.py tests/test_authorization.py tests/test_objective_api.py tests/test_llm_api.py tests/test_llm_validation.py
```

## Observed PostgreSQL errors

| Operation | SQLSTATE | Constraint or diagnostic |
|---|---|---|
| Release UPDATE and DELETE | `23514` | `immutable_grade_releases` trigger, no constraint name in the exception |
| Final-grade UPDATE and DELETE | `23514` | `immutable_final_grades` trigger, no constraint name in the exception |
| Duplicate final-grade release | `23505` | `uq_grade_release_final_grade` |
| Duplicate submission release | `23505` | `uq_grade_release_submission` |
| Invalid final-grade composite identity | `23503` | `fk_grade_release_final_grade_identity` |
| Missing actor or feedback | `23502` | `released_by_id` or `feedback_snapshot`, no constraint name |

The two uniqueness probes isolate each unique key with synthetic identities. Every expected SQL error runs inside a savepoint. The rollback test flushes the release insert and status update, checks from an independent PostgreSQL backend that neither is visible, then forces division by zero. After rollback, the independent reader still observes `SUBMITTED` and zero releases. A fresh authorized attempt succeeds.

## Verification result

The final PostgreSQL run reported **17 passed**, and the focused local run reported **243 passed**, both with zero failures, skips, or deselections. An initial PostgreSQL run reported 15 passed and 1 failed because the test expected the final-grade rejection message after objective release. The actual objective enqueue path rejects `GRADED` at its status guard first. The test now checks that behavior and still requires HTTP 409 and no extra run.

Read-only connections authenticated from the root `.env` before and after the runs. The protected databases retained their revisions (`e8f4a6c2b901` and `b7d1c9a4e6f2`) and all public table counts. Across both PostgreSQL runs the disposable database went from 222 to 259 assignments, 226 to 263 submissions, 57 to 92 final grades, and 0 to 20 releases. Fingerprints of all seven pre-existing queued objective runs and the running objective run `5c7a1298-02fb-4d9d-b2f5-bc789bff9fcc`, their submissions, and their persisted results matched before and after.

Fresh objective and LLM requests go through the guarded enqueue services. LLM provider retry operates within a claimed run. Stale LLM recovery marks a run failed and leaves any new request to the guarded enqueue path. Both workers can claim already-queued records. Queue claim races and student HTTP behavior are outside this checkpoint.
