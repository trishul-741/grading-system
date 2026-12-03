# Phase 14A.2 practical test environment

Created `grading_e2e_test` in `grading-postgres` from the schema of `grading_concurrency_test` at `c81b27e5d904`. The restore used a custom-format schema-only dump with a single transaction. Only operation-owned temporary dump files were removed. The destination initially existed in a restored but unstamped state when the first byte comparison disagreed. The follow-up showed PostgreSQL had re-rendered ten check constraints and two partial-index predicates using equivalent item casts instead of a whole-array cast. After normalizing those casts and pg_dump restriction tokens, the schema dumps matched. No schema repair or second restore was needed.

Application-role authentication confirmed the actual destination, zero rows in all 25 application tables, and an empty Alembic version table before stamping. The source and destination inventories matched across 214 constraints and 9 enabled application triggers. Checks included both immutability triggers, the composite final-grade identity, both release identity foreign keys, and application-role schema usage and table CRUD permissions. The normalized dump comparison also covers the table definitions, indexes, functions, and trigger definitions.

`alembic current` and `alembic heads` reported `c81b27e5d904 (head)`. `alembic check` reported **No new upgrade operations detected**. Schema cloning and stamping do not verify empty-database bootstrap or migration replay.

## PowerShell reproduction

Run in a dedicated PowerShell process from `D:\grading-system-main\backend`. The creation block is for a fresh destination only. The existing verification database is already stamped. If setup fails after creating a database, inspect and report its partial state before taking any recovery action.

### Create and restore

```powershell
Set-Location 'D:\grading-system-main\backend'
$workers = Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.Name -notmatch '^(powershell|pwsh|cmd)\.exe$' -and $_.CommandLine -match '(?i)app\.(grading|llm_grading)\.worker|(?:grading|llm_grading)[\\/]worker\.py|objective[_-]worker|llm[_-]worker' }
if ($workers) { $workers | Select-Object ProcessId,Name; throw 'Grading worker detected' }
$containers = @(docker ps --format '{{.Names}}')
if ($LASTEXITCODE -ne 0 -or $containers.Count -ne 1 -or $containers[0] -ne 'grading-postgres') { throw 'Unexpected Docker container inventory' }
$setup = @'
set -eu
role=${POSTGRES_USER:-postgres}
exists=$(psql -X -w -At -U "$role" -d postgres -c "SELECT count(*) FROM pg_database WHERE datname='grading_e2e_test'")
[ "$exists" = 0 ] || { echo 'Destination already exists; stopped'; exit 1; }
rev=$(psql -X -w -At -U "$role" -d grading_concurrency_test -c "TABLE public.alembic_version")
[ "$rev" = c81b27e5d904 ]
tmp=$(mktemp -d)
trap 'rm -f "$tmp/schema.dump"; rmdir "$tmp"' EXIT
PGOPTIONS='-c default_transaction_read_only=on' pg_dump -w -U "$role" -Fc --schema-only -f "$tmp/schema.dump" grading_concurrency_test
createdb -w -U "$role" --template=template0 grading_e2e_test
echo 'Destination created'
pg_restore -w -U "$role" --schema-only --no-owner --no-privileges --single-transaction --exit-on-error -d grading_e2e_test "$tmp/schema.dump"
echo 'Schema restored'
'@
$encoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes(($setup -replace "`r", "") + "`n"))
docker exec grading-postgres sh -c "echo $encoded | base64 -d | sh -eu"
if ($LASTEXITCODE -ne 0) { throw 'Schema setup failed. Inspect the destination before recovery.' }
```

### Verify schema and empty tables before stamping

```powershell
$verify = @'
import os, re, subprocess, sys, json
from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
def dump(name):
    shell = 'exec pg_dump -w -U "${POSTGRES_USER:-postgres}" --schema-only --no-owner --no-privileges "$1"'
    return subprocess.check_output(["docker","exec","grading-postgres","sh","-c",shell,"dump",name],text=True)
def normalized(sql):
    sql = re.sub(r"^\\(?:un)?restrict .*\n", "", sql, flags=re.M)
    sql = re.sub(r"\(\(ARRAY\[([^\]\n]+)\]\)::text\[\]\)",r"(ARRAY[\1])",sql)
    return re.sub(r"\('([A-Z_]+)'::character varying\)::text",r"'\1'::character varying",sql)
def inspect(c):
    def q(sql):
        return c.execute(text(sql)).all()
    tables=[r[0] for r in q("select tablename from pg_tables where schemaname='public' order by 1")]
    constraints=q("select conname, contype, convalidated from pg_constraint where connamespace='public'::regnamespace order by 1")
    triggers=q("select tgname,tgenabled from pg_trigger where not tgisinternal and tgrelid in (select oid from pg_class where relnamespace='public'::regnamespace) order by 1")
    return tables,constraints,triggers
try:
    source="grading_concurrency_test"
    target="grading_e2e_test"
    assert normalized(dump(source)) == normalized(dump(target)), "normalized schema SQL"
    root=make_url(dotenv_values("../.env")["DATABASE_URL"])
    options={"connect_timeout":5,"options":"-c default_transaction_read_only=on -c statement_timeout=5000"}
    with create_engine(root.set(database=source),connect_args=options).connect() as src:
        assert src.execute(text("select current_database(),version_num from alembic_version")).all()==[(source,"c81b27e5d904")]
        expected=inspect(src)
    with create_engine(root.set(database=target),connect_args=options).connect() as db:
        assert db.scalar(text("select current_database()")) == target
        tables, constraints, triggers = inspect(db)
        assert (tables,constraints,triggers)==expected
        assert {"uq_final_grade_identity","fk_grade_release_final_grade_identity","fk_grade_release_submission_identity"} <= {r[0] for r in constraints}
        assert {("immutable_final_grades","O"),("immutable_grade_releases","O")} <= set(triggers)
        assert db.scalar(text("SELECT has_schema_privilege('public','USAGE')"))
        for table in tables:
            assert table.isidentifier()
            for privilege in ("SELECT","INSERT","UPDATE","DELETE"):
                assert db.scalar(text("SELECT has_table_privilege(:t,:p)"),{"t":"public."+table,"p":privilege})
            assert db.scalar(text(f"SELECT count(*) FROM public.{table}")) == 0, table
        print(f"Verified {target}: {len(tables)-1} empty application tables, {len(constraints)} constraints, {len(triggers)} triggers; SQL schema and app permissions verified")
except Exception as error:
    print("Verification failed:",type(error).__name__, str(error) if isinstance(error, AssertionError) else "", file=sys.stderr)
    raise SystemExit(1)
'@
$verify | ..\.venv\Scripts\python.exe -B -
if ($LASTEXITCODE -ne 0) { throw 'Schema verification failed' }
```

### Stamp and check

```powershell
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
$python = '..\.venv\Scripts\python.exe'
$env:DATABASE_URL = $preflight | & $python -B - unstamped
if ($LASTEXITCODE -ne 0 -or -not $env:DATABASE_URL) { throw 'Database preflight failed' }
try {
    & $python -B -m alembic stamp c81b27e5d904
    if ($LASTEXITCODE -ne 0) { throw 'Stamp failed' }
    & $python -B -m alembic current
    if ($LASTEXITCODE -ne 0) { throw 'Current failed' }
    & $python -B -m alembic heads
    if ($LASTEXITCODE -ne 0) { throw 'Heads failed' }
    & $python -B -m alembic check
    $checkExit = $LASTEXITCODE
} finally {
    Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
}
if ($checkExit -ne 0) { throw 'Alembic check reported drift or failed' }
```

### Run mock-provider tests sequentially

The authenticated preflight runs before each module. The existing function-scoped LLM and reliability fixtures additionally assert no unrelated active LLM work before each test case, and the reliability fixture checks for running experiments. Fixture cleanup targets only UUIDs created by that scenario. Keep external workers stopped. The credential-bearing URLs stay in process scope and are cleared at the end.

```powershell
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
$python = '..\.venv\Scripts\python.exe'
$env:EXECUTION_DOCKER_TESTS = '0'
$env:DATABASE_URL = 'sqlite+pysqlite:///:memory:'
Remove-Item Env:PYTEST_ADDOPTS,Env:LLM_GRADING_API_KEY,Env:OPENAI_API_KEY -ErrorAction SilentlyContinue
$env:LLM_GRADING_INTEGRATION_TESTS = '1'
$env:RELIABILITY_INTEGRATION_TESTS = '1'
function Run-GlobalTests($module, $selection) {
    $target = $preflight | & $python -B - stamped
    if ($LASTEXITCODE -ne 0 -or -not $target) { throw 'Database preflight failed' }
    $env:LLM_GRADING_TEST_DATABASE_URL = $target
    $env:RELIABILITY_TEST_DATABASE_URL = $target
    $argsForPytest = @('-q','--tb=short',$module)
    if ($selection) { $argsForPytest += @('-k',$selection) }
    Write-Output "$module $selection"
    & $python -B -m pytest @argsForPytest
    if ($LASTEXITCODE -ne 0) { $script:failed = $true }
}
$failed = $false
try {
    Run-GlobalTests 'tests/test_llm_integration.py' 'workers_claim_exactly_once or worker_skips_locked or rubric_snapshot_survives or stale_worker_recovery'
    Run-GlobalTests 'tests/test_reliability_integration.py' 'repetitions_have_distinct or provider_failures or changed_rubric or cancellation_fences'
    Run-GlobalTests 'tests/test_llm_integration.py'
    Run-GlobalTests 'tests/test_reliability_integration.py'
} finally {
    Remove-Item Env:DATABASE_URL,Env:LLM_GRADING_TEST_DATABASE_URL,Env:RELIABILITY_TEST_DATABASE_URL,Env:LLM_GRADING_INTEGRATION_TESTS,Env:RELIABILITY_INTEGRATION_TESTS,Env:EXECUTION_DOCKER_TESTS -ErrorAction SilentlyContinue
}
if ($failed) { throw 'One or more worker suites failed' }
```

## Results

| Run | Passed | Failed | Skipped | Deselected | Blocked |
|---|---:|---:|---:|---:|---:|
| Focused LLM worker cases | 4 | 0 | 0 | 3 | 0 |
| Focused reliability worker cases | 4 | 0 | 0 | 3 | 0 |
| Complete PostgreSQL LLM integration module | 7 | 0 | 0 | 0 | 0 |
| Complete PostgreSQL reliability integration module | 7 | 0 | 0 | 0 | 0 |

The LLM suite passed exact-once claiming, locked-row handling, result persistence without duplicates, rubric snapshot preservation, and stale recovery. The reliability suite passed repeated-run isolation, mock provider failure classification, rubric-change handling, and cancellation fencing. No production defect was reproduced. Live-provider behavior and real Docker C++ execution remain unverified.

## Final database safety comparison

| Database | Revision | Assignments | Submissions | Objective runs | LLM runs | Final grades | Releases |
|---|---|---:|---:|---:|---:|---:|---:|
| `grading_db` | `e8f4a6c2b901` | 1 → 1 | 2 → 2 | 3 → 3 | 0 → 0 | Absent | Absent |
| `grading_test` | `b7d1c9a4e6f2` | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 | Absent | Absent |
| `grading_concurrency_test` | `c81b27e5d904` | 606 → 606 | 610 → 610 | 419 → 419 | 264 → 264 | 380 → 380 | 178 → 178 |
| `grading_e2e_test` | `c81b27e5d904` | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 |

Every public table count and grading status count in the three existing databases matched. The seven queued objective jobs and running job `5c7a1298-02fb-4d9d-b2f5-bc789bff9fcc` retained their IDs, statuses, and full-row fingerprints, including the submission and persisted results. The new database has one Alembic version row and zero application rows after cleanup. There are no active grading jobs or experiments in the new database. No database was dropped, and no migrations were replayed.

