# Phase 13D.4 PostgreSQL release concurrency verification

The focused module uses separate PostgreSQL sessions, bounded connection, lock, statement, and thread waits, and a gate immediately after the first operation acquires its real assignment row lock. The observer checks `pg_stat_activity` and `pg_blocking_pids()` before opening the gate. Student readers use PostgreSQL `READ COMMITTED` with two independent sessions and a barrier while both release writes have been flushed but are uncommitted.

## PowerShell reproduction

Check local Windows processes and containers for grading workers before fixture writes. Stop if a grading worker is active. The fixtures already require the live database to be `grading_concurrency_test` at `c81b27e5d904`. The suite adds synthetic data and leaves the global queue alone.

```powershell
Set-Location 'D:\grading-system-main\backend'
$python = '..\.venv\Scripts\python.exe'
$env:PHASE13D_RELEASE_TEST_DATABASE_URL = (& $python -B -c "from dotenv import dotenv_values; from sqlalchemy.engine import make_url; print(make_url(dotenv_values('../.env')['DATABASE_URL']).set(database='grading_concurrency_test').render_as_string(hide_password=False))").Trim()
$env:PHASE13D_RELEASE_CONCURRENCY_TESTS = '1'
$env:PHASE13D_RELEASE_POSTGRES_TESTS = '1'
Remove-Item Env:EXECUTION_DOCKER_TESTS -ErrorAction SilentlyContinue
try {
    & $python -B -m pytest -q -s --tb=short tests/test_grade_release_concurrency.py
    $concurrencyExit = $LASTEXITCODE
    & $python -B -m pytest -q -s --tb=short tests/test_grade_release_postgres.py tests/test_grade_release_api_postgres.py
    $regressionExit = $LASTEXITCODE
} finally {
    Remove-Item Env:PHASE13D_RELEASE_TEST_DATABASE_URL,Env:PHASE13D_RELEASE_CONCURRENCY_TESTS,Env:PHASE13D_RELEASE_POSTGRES_TESTS -ErrorAction SilentlyContinue
}
if ($concurrencyExit -ne 0 -or $regressionExit -ne 0) { throw "Concurrency exit $concurrencyExit, regression exit $regressionExit" }
```

## Observed overlap

PID pairs are in lock-holder / contender order. Every pair below had a PostgreSQL `transactionid` lock wait except the denied authorization probe, which completed while the authorized holder still held the lock.

| Ordering | Backend PIDs | Observed outcome |
|---|---|---|
| Identical releases | 293 / 294 | Same release ID and a single `GRADED` submission |
| Conflicting releases | 295 / 294 | First accepted, second rejected with release conflict |
| Authorized release / unauthorized request | 295 / 293 | Release accepted, contender denied with 403 before acquiring a lock |
| Release / finalization | 293 / 295 | No grade found by release, finalization committed |
| Finalization / release | 293 / 295 | Finalization committed and waiting release found the grade |
| Failed finalization / release | 294 / 295 | Insert rolled back, waiting release found no grade |
| Finalization / objective enqueue | 293 / 294 | Finalized, enqueue rejected |
| Finalization / LLM enqueue | 294 / 293 | Finalized, enqueue rejected |
| Objective enqueue / finalization | 293 / 295 | Enqueued, finalization rejected due to submission status |
| LLM enqueue / finalization | 295 / 293 | Both committed, separate release attempt blocked by active work |
| Release / objective enqueue | 293 / 295 | Released, enqueue rejected by status guard |
| Release / LLM enqueue | 295 / 294 | Released, enqueue rejected by final-grade guard |
| Objective enqueue attempt / release | 295 / 293 | Enqueue rejected, release committed |
| LLM enqueue attempt / release | 293 / 294 | Enqueue rejected, release committed |
| Release / objective completion | 294 / 295 | Active work blocked release, completion committed |
| Release / LLM completion | 294 / 295 | Active work blocked release, completion committed |
| Release / objective failure | 293 / 294 | Active work blocked release, terminal failure committed |
| Release / LLM failure | 295 / 293 | Active work blocked release, terminal failure committed |
| Objective completion / release | 294 / 295 | Completion committed, release succeeded |
| LLM completion / release | 293 / 295 | Completion committed, release succeeded |
| Objective failure / release | 293 / 295 | Terminal failure of the additional run committed, historical release succeeded |
| LLM failure / release | 293 / 294 | Terminal failure of the additional run committed, historical release succeeded |
| Release / scoped objective claim | 293 / 294 | Active work blocked release, scoped claim succeeded |
| Scoped objective claim / release | 295 / 293 | Scoped claim succeeded, active work blocked release |
| Release / configuration mutation | 293 / 294 | Historical grade released and configuration update preserved |
| Configuration mutation / release | 295 / 294 | Updated configuration committed, release retained historical snapshot |
| Release / applicable case creation | 295 / 293 | Release committed first and survived later adverse resolution unchanged |
| Applicable case creation / release | 294 / 293 | New unresolved case blocked release |
| Release / reviewer assignment | 294 / 295 | Unresolved case blocked release, assignment succeeded |
| Release / review start | 295 / 293 | Unresolved case blocked release, start succeeded |
| Release / review submission | 294 / 295 | Unresolved case blocked release, review submission succeeded |
| Release / sufficient resolution | 294 / 295 | Unresolved case blocked release before resolution |
| Release / adverse resolution | 294 / 295 | Unresolved case blocked release before adverse resolution |
| Reviewer assignment / release | 294 / 295 | Assignment committed, unresolved case blocked release |
| Review start / release | 293 / 295 | Start committed, unresolved case blocked release |
| Review submission / release | 295 / 293 | Review submitted, unresolved case blocked release |
| Sufficient resolution / release | 295 / 294 | Resolution committed and waiting release succeeded |
| Adverse resolution / release | 293 / 294 | Adverse resolution committed and blocked release |
| Sufficient resolution with another open case / release | 293 / 295 | Second case still blocked release until separately resolved |
| Release / conditional status mutation | 295 / 293 | Release committed, status update matched zero rows, retry succeeded |
| Conditional status mutation / release | 294 / 293 | Status became `FAILED`, release rejected |
| Release retry / late objective completion | 293 / 295 | Original release returned and worker preserved `GRADED` |

Student visibility used writer/reader/reader PIDs **293/294/295** for commit and **293/295/294** for rollback. Both readers saw the approved 404 while the writer had two flushed writes. After commit both saw the same complete payload, and the stored rows matched before and after retrieval. After rollback both still saw 404 and the submission remained `SUBMITTED`. No read lock wait was required.

Worker races with already-finalized submissions used only fresh synthetic active runs. A normal successful new release while a run remains active is unreachable through the tested release service. The LLM global `claim_next()` race remains untested because that entry point cannot target a fresh fixture ID. LLM completion and failure exercised the real scoped ownership paths. The conditional status probe uses a test-owned SQL update. Application status paths are covered by objective enqueue, claim, and completion scenarios. Review races model a later evidence downgrade on a fresh synthetic LLM run while preserving its immutable historical final grade.

## Original defect and Phase 13D.4-FIX

**Original reproduction.** With completed, eligible LLM evidence on a `SUBMITTED` fixture, enqueue another LLM run and let it acquire the assignment lock first. A concurrent finalization selecting the older completed run waited, then committed after enqueue left a new run `QUEUED`. Release returned `409 ACTIVE_GRADING_WORK`. The fixture retired only its own queued run.

**Root cause and correction.** The candidate assessment checks the selected runs and submission status. LLM enqueue leaves that status at `SUBMITTED`, and the release-only active-work check was inline. The fix extracts the release query into `has_active_grading_work`, which locks matching objective and LLM rows in that order for the assignment and submission. Finalization keeps the existing assignment lock through candidate assessment, checks for `QUEUED` or `RUNNING` work immediately before constructing a new grade, and returns `409 ACTIVE_GRADING_WORK` when a match exists. The existing-final-grade retry and conflict checks still run first. Enqueue and submission status behavior remain as before.

**Reproduce the fix verification.** Run the following PowerShell commands after the same worker and database preflight. The standalone failing-test reproduction is intentionally run before the whole concurrency module. The legacy Phase 12C module uses its pre-existing opt-in and URL variable.

```powershell
Set-Location 'D:\grading-system-main\backend'
$python = '..\.venv\Scripts\python.exe'
$env:PHASE13D_RELEASE_TEST_DATABASE_URL = (& $python -B -c "from dotenv import dotenv_values; from sqlalchemy.engine import make_url; print(make_url(dotenv_values('../.env')['DATABASE_URL']).set(database='grading_concurrency_test').render_as_string(hide_password=False))").Trim()
$env:PHASE12B_TEST_DATABASE_URL = $env:PHASE13D_RELEASE_TEST_DATABASE_URL
$env:PHASE12C_FINAL_GRADE_TESTS = '1'
$env:PHASE13D_RELEASE_POSTGRES_TESTS = '1'
$env:PHASE13D_RELEASE_CONCURRENCY_TESTS = '1'
Remove-Item Env:EXECUTION_DOCKER_TESTS -ErrorAction SilentlyContinue
try {
    foreach ($target in @(
        'tests/test_grade_release_concurrency.py::test_finalization_and_enqueue[enqueue-first-llm]',
        'tests/test_grade_release_concurrency.py',
        'tests/test_final_grade_postgres.py',
        'tests/test_grade_release_postgres.py',
        'tests/test_grade_release_api_postgres.py'
    )) {
        & $python -B -m pytest -q -s --tb=short $target
        if ($LASTEXITCODE -ne 0) { throw "$target failed" }
    }
} finally {
    Remove-Item Env:PHASE13D_RELEASE_TEST_DATABASE_URL,Env:PHASE12B_TEST_DATABASE_URL,Env:PHASE12C_FINAL_GRADE_TESTS,Env:PHASE13D_RELEASE_POSTGRES_TESTS,Env:PHASE13D_RELEASE_CONCURRENCY_TESTS -ErrorAction SilentlyContinue
}
& $python -B -m pytest -q --tb=short tests/test_grade_aggregation_service.py -k 'finalization_active_work_scope or identical_finalization or finalizes_objective_grade'
& $python -B -m pytest -q --tb=short tests/test_grade_aggregation_service.py tests/test_grade_aggregation.py tests/test_objective_grading.py tests/test_objective_api.py tests/test_llm_api.py tests/test_llm_worker.py tests/test_grade_release_service.py tests/test_student_feedback_service.py
```

## Original Phase 13D.4 results and database comparison

| Run | Passed | Failed | Skipped | Deselected | Blocked |
|---|---:|---:|---:|---:|---:|
| PostgreSQL concurrency | 43 | 1 | 0 | 0 | 0 |
| PostgreSQL persistence and authenticated HTTP regression | 23 | 0 | 0 | 0 | 0 |

Both protected databases retained their revisions and all public table counts. The disposable database remained at `c81b27e5d904`.

| Disposable table | Before | After |
|---|---:|---:|
| Assignments | 296 | 368 |
| Submissions | 300 | 372 |
| Objective runs | 197 | 246 |
| LLM runs | 123 | 160 |
| Final grades | 128 | 197 |
| Releases | 46 | 90 |

All eight active objective runs, their submissions, and persisted results matched full-row fingerprints, including running job `5c7a1298-02fb-4d9d-b2f5-bc789bff9fcc`. There were zero active LLM runs before and after. Phase 13D.4 verification ran to completion with one outstanding production failure. Phase 13D.5 was not started.

## Phase 13D.4-FIX results

| Run | Passed | Failed | Skipped | Deselected |
|---|---:|---:|---:|---:|
| Original failing test, standalone after correction | 1 | 0 | 0 | 0 |
| Complete concurrency module before correction | 43 | 1 | 0 | 0 |
| Complete concurrency module after correction | 44 | 0 | 0 | 0 |
| Phase 12C PostgreSQL initial run after correction | 19 | 1 | 0 | 0 |
| Phase 12C PostgreSQL after fixture repair | 20 | 0 | 0 | 0 |
| Phase 13D.2 PostgreSQL persistence | 17 | 0 | 0 | 0 |
| Phase 13D.3 PostgreSQL authenticated HTTP | 6 | 0 | 0 | 0 |
| Focused local finalization | 11 | 0 | 0 | 43 |
| Local finalization, aggregation, grading and release regressions | 287 | 0 | 0 | 0 |

The focused cases keep the selected evidence completed and cover both active statuses for both graders, terminal work, and active work on another submission under the same assignment. They check for an absent final grade and unchanged run and submission statuses on rejection. The historical retry and conflict test runs with retained active work. The legacy test repair prepares conflicting evidence before finalization and expects the existing enqueue guard to reject an enqueue that loses the race. The original failing concurrency test and its assertions were unchanged.

The standalone reproduction observed PID 656 waiting on PID 655 with `transactionid`. Enqueue committed and finalization returned `409 ACTIVE_GRADING_WORK`. The complete module again observed 41 `transactionid` waits, with no deadlock observed. The enqueue races in that run were as follows.

| First / second operation | Holder / waiter PIDs | Result |
|---|---|---|
| Finalization / objective enqueue | 659 / 660 | Finalization committed, enqueue rejected |
| Finalization / LLM enqueue | 661 / 659 | Finalization committed, enqueue rejected |
| Objective enqueue / finalization | 659 / 660 | Enqueue committed, finalization rejected with `SUBMISSION_STATUS_INELIGIBLE` |
| LLM enqueue / finalization | 660 / 659 | Enqueue committed, finalization rejected with `ACTIVE_GRADING_WORK` |

Authenticated before and after using the root `.env`. The protected databases retained their revisions, all public table counts, and run-status counts. Across all verification runs, including the two Phase 12C runs, the disposable database remained at `c81b27e5d904`.

| Disposable table | Before | After |
|---|---:|---:|
| Assignments | 368 | 493 |
| Submissions | 372 | 497 |
| Objective runs | 246 | 340 |
| LLM runs | 160 | 213 |
| Final grades | 197 | 296 |
| Releases | 90 | 134 |

The seven existing queued and one existing running objective jobs retained their statuses and their full run, submission, and result fingerprints. There were zero active LLM jobs before and after. The full backend suite and the unscoped LLM `claim_next()` race remain unrun. No migration was needed, and Phase 13D.5 was not started.
