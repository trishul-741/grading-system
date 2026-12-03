# Phase 14B.1 real Docker verification

## Environment and image

Docker Desktop Engine 29.9.3 reported Linux/amd64, cgroup v2 with `cgroupfs`, built-in seccomp, and memory, swap, PID, CPU quota and CPU period controls. No daemon warnings or grading workers were detected before the run. The application role authenticated from the root `.env` to an empty `grading_e2e_test` at `c81b27e5d904`.

The existing `grading-cpp:1` image ID was `sha256:2b0b3445b02673a2052bc19b6c1a69e8064336d520b7ec9e88ec6b88b03a8225`. Its Linux/amd64 metadata matches the Dockerfile's user `10001:10001` and entrypoint `/usr/bin/python3 -I /opt/execution/phase_runner.py`; it declares no volumes or ONBUILD commands. The embedded runner was copied from an **unstarted** container created by immutable image ID, then compared byte-for-byte to the checkout. Both SHA-256 hashes were `fcfaa70c68cf3523ba875eacb304edbc3a6223bdb4e4790683493bf432a11176`. The embedded file was root-owned with mode `0555`. The inspection container was removed. These checks establish runner compatibility. No image was rebuilt, overwritten, or removed.

The existing test programs were reviewed before execution. They use bounded compile and run containers, and the process-limit case uses a finite 128-attempt loop. A live test-container inspection recorded `Privileged=false`, user `10001:10001`, network `none`, read-only root, `CapDrop=["ALL"]`, `no-new-privileges=true`, a 32-PID limit, and a one-CPU quota. The observed compile container had equal memory and swap ceilings of 512 MiB.

## Results and exercised controls

| Suite | Passed | Failed | Skipped | Deselected | Duration |
|---|---:|---:|---:|---:|---:|
| Real Docker execution | 23 | 0 | 0 | 0 | 96.82 s |
| Real Docker objective grading | 3 | 0 | 0 | 5 | 21.60 s |

The execution tests exercised successful compilation and execution, stdin, invalid C++, runtime exit codes and signals, compile and run deadlines, SIGTERM resistance, bounded stdout and stderr, cgroup memory exhaustion, PID exhaustion, tmpfs inode exhaustion, network egress rejection, non-root identity, blocked writes under /etc, writable workspace, supervisor integrity, descendant cleanup, and cancellation. Successful runs exercised the valid compiled artifact handoff. The four separate POSIX invalid-artifact cases were outside this run. Capability drops, no-new-privileges, swap settings and CPU quota were observed in Docker metadata. The tests did not independently measure those controls. The filesystem probe showed that the /etc write was blocked, which alone does not distinguish read-only mount enforcement from file permissions.

| Objective case | Workers’ observed result | Database verification |
|---|---|---|
| Approved tests only | COMPLETED, 2 passed, 0 failed, 100.000%; both executions SUCCESS | Both approved results persisted and the submission moved from QUEUED to SUBMITTED |
| Snapshots after editing and deleting tests | COMPLETED, 2 passed, 0 failed, 100.000%; both executions SUCCESS | Original input and expected outputs persisted, including the deleted hidden test snapshot |
| Invalid C++ | COMPLETED, 0 passed, 2 failed, 0.000%; both results COMPILE_ERROR | Both compile errors and zero score persisted |

All scores and run states matched expectations. Only the first objective case asserts the final submission status. The suite does not exercise a successful execution with wrong output or an infrastructure failure during objective grading. Execution cancellation is covered separately in the engine suite.

## Cleanup and preservation

Post-run inspection found no running or stopped managed grading containers. The test workspaces and temporary artifacts were container-scoped. Only the existing PostgreSQL container was running, and the grading image ID was unchanged. The objective fixtures cleaned up their own rows. The e2e database retained only the Alembic version row, with no active jobs and no running experiments. Process-only test overrides were cleared.

| Database | Revision | Assignments | Submissions | Objective / LLM runs | Final grades / releases |
|---|---|---:|---:|---:|---:|
| grading_db | e8f4a6c2b901 | 1 → 1 | 2 → 2 | 3 / 0 → 3 / 0 | Absent |
| grading_test | b7d1c9a4e6f2 | 0 → 0 | 0 → 0 | 0 / 0 → 0 / 0 | Absent |
| grading_concurrency_test | c81b27e5d904 | 606 → 606 | 610 → 610 | 419 / 264 → 419 / 264 | 380 / 178 → 380 / 178 |
| grading_e2e_test | c81b27e5d904 | 0 → 0 | 0 → 0 | 0 / 0 → 0 / 0 | 0 / 0 → 0 / 0 |

All protected public table counts and statuses matched. Full-row fingerprints matched for all eight existing active runs and their submissions and results, including running objective job `5c7a1298-02fb-4d9d-b2f5-bc789bff9fcc`. No production defect was reproduced. Live LLM grading and later verification phases were outside this checkpoint.

## PowerShell reproduction

Check for active grading workers and existing managed grading containers first. Confirm the reviewed image ID, runner bytes, and daemon controls before enabling the Docker flag. Use a disposable worker or approved workstation and run the tests serially. The first suite uses SQLite configuration and no PostgreSQL opt-ins. The objective suite authenticates to the exact disposable database and checks its queues and revision before fixtures are written. It uses the existing scoped fixture cleanup.

```powershell
Set-Location 'D:\grading-system-main\backend'
$python = 'D:\grading-system-main\.venv\Scripts\python.exe'
$flags = 'AUTH_INTEGRATION_TESTS','OBJECTIVE_GRADING_INTEGRATION_TESTS','LLM_GRADING_INTEGRATION_TESTS','RELIABILITY_INTEGRATION_TESTS','PHASE12B_WORKER_CONCURRENCY_TESTS','PHASE12C_FINAL_GRADE_TESTS','PHASE13D_RELEASE_POSTGRES_TESTS','PHASE13D_RELEASE_CONCURRENCY_TESTS'
foreach ($flag in $flags) { Set-Item "Env:$flag" '0' }
Remove-Item Env:PYTEST_ADDOPTS,Env:LLM_GRADING_API_KEY,Env:OPENAI_API_KEY -ErrorAction SilentlyContinue
$env:DATABASE_URL = 'sqlite+pysqlite:///:memory:'
$env:EXECUTION_DOCKER_TESTS = '1'
try {
    & $python -B -m pytest -q tests/test_execution_integration.py -rs
    if ($LASTEXITCODE -ne 0) { throw 'Execution suite failed. Inspect failures before proceeding.' }
    $preflight = @'
import sys
from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
try:
    url=make_url(dotenv_values("../.env")["DATABASE_URL"]).set(database="grading_e2e_test")
    with create_engine(url,connect_args={"connect_timeout":5,"options":"-c default_transaction_read_only=on -c statement_timeout=5000"}).connect() as db:
        assert db.scalar(text("select current_database()"))=="grading_e2e_test"
        for table in ("objective_grading_runs","llm_grading_runs","grading_experiments"):
            assert db.scalar(text(f"select count(*) from {table} where status in ('QUEUED','RUNNING')"))==0
        assert db.execute(text("select version_num from alembic_version")).all() == ([] if sys.argv[1]=="unstamped" else [("c81b27e5d904",)])
    print(url.render_as_string(hide_password=False))
except Exception as e:
    print("Target preflight failed: "+type(e).__name__,file=sys.stderr)
    raise SystemExit(1)
'@
    $url = $preflight | & $python -B - stamped
    if ($LASTEXITCODE -ne 0 -or -not $url) { throw 'E2E target preflight failed' }
    $env:OBJECTIVE_GRADING_TEST_DATABASE_URL = $url
    $env:DATABASE_URL = $url
    $env:OBJECTIVE_GRADING_INTEGRATION_TESTS = '1'
    & $python -B -m pytest -q tests/test_objective_integration.py -k test_real_docker -rs --log-cli-level=INFO
    if ($LASTEXITCODE -ne 0) { throw 'Objective suite failed' }
} finally {
    foreach ($name in ($flags + @('DATABASE_URL','OBJECTIVE_GRADING_TEST_DATABASE_URL','EXECUTION_DOCKER_TESTS'))) {
        Remove-Item "Env:$name" -ErrorAction SilentlyContinue
    }
}
```


