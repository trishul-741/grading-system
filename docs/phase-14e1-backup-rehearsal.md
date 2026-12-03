# Phase 14E.1 backup readiness and migration rehearsal

## Phase 14D completion

Database verification confirmed objective run `4f61441a-5bbb-4a9b-94cc-9fa92747372e` as `COMPLETED`, with one persisted `PASSED` result and `100.000` correctness. Submission `cefe50f3-19e0-4380-86ae-2b218ceb43cb` is `GRADED`. Final grade `f0443cff-7bc6-485e-913e-9f340df47597` is `100.00`. Release `305c00c2-22ea-4e34-9ad3-81291f219a20` references that final grade, identifies the assignment owner as releasing actor, and stores the expected feedback and one passing test. Gemini run `ab970573-f8d9-4637-ad6b-d57471b96c5b` remains `COMPLETED` at `5.00 / 5.00` and `100.0000`, with one attempt, 1,264 ms, 857 tokens, and one persisted result with sufficient direct evidence.

The operator reported successful Swagger finalization, release, owning-student retrieval, and second-student access protection. This checkpoint independently verified the persisted rows. It did not repeat the HTTP calls.

## Read-only inventory

| Database | Revision | Application tables | Active objective | Active LLM |
|---|---|---:|---|---|
| `grading_db` | `e8f4a6c2b901` | 18 | 0 | 0 |
| `grading_test` | `b7d1c9a4e6f2` | 22 | 0 | 0 |
| `grading_concurrency_test` | `c81b27e5d904` | 25 | 7 QUEUED, 1 RUNNING | 0 |
| `grading_e2e_test` | `c81b27e5d904` | 25 | 0 | 0 |

The running objective ID is `5c7a1298-02fb-4d9d-b2f5-bc789bff9fcc`. The queued IDs are `443bc1f3-4bb6-4220-83c5-b0d12837c05c`, `48d46cb7-1163-49b2-b071-b845664e1b40`, `bbcd36e0-af1c-49f0-a962-ebc440d266f0`, `be7fd2e0-1525-4305-8d05-994f4831b1e8`, `d224f2fe-699b-4b67-9996-f61313be3286`, `d7ab630b-611e-4f92-9fbe-4563bb06c243`, and `fd7be4e4-976c-4c1f-80a3-62b774cf10de`. Their fingerprints were read without changing any job. The cluster also has the maintenance database `postgres` and standard templates `template0` and `template1`. There is no `grading_migration_rehearsal` database.

| Public table | grading_db | grading_test | grading_concurrency_test | grading_e2e_test |
|---|---:|---:|---:|---:|
| adversarial_cases | 0 | 0 | 0 | 0 |
| alembic_version | 1 | 1 | 1 | 1 |
| assignment_ta_memberships | 0 | 0 | 12 | 0 |
| assignments | 1 | 0 | 606 | 2 |
| auth_sessions | 8 | 0 | 69 | 8 |
| escalation_audit_events | Absent | 0 | 72 | 0 |
| escalation_cases | Absent | 0 | 115 | 0 |
| escalation_review_events | Absent | 0 | 358 | 0 |
| escalation_review_submissions | Absent | 0 | 86 | 0 |
| experiment_attempts | 0 | 0 | 0 | 0 |
| experiment_submissions | 0 | 0 | 0 | 0 |
| final_grades | Absent | Absent | 380 | 1 |
| grade_aggregation_approvals | Absent | Absent | 682 | 1 |
| grade_releases | Absent | Absent | 178 | 1 |
| grading_experiments | 0 | 0 | 0 | 0 |
| human_criterion_results | 0 | 0 | 0 | 0 |
| human_evaluations | 0 | 0 | 0 | 0 |
| llm_criterion_results | 0 | 0 | 248 | 1 |
| llm_grading_runs | 0 | 0 | 264 | 3 |
| objective_grading_runs | 3 | 0 | 419 | 1 |
| objective_test_results | 9 | 0 | 442 | 1 |
| reference_solutions | 0 | 0 | 0 | 0 |
| rubrics | 1 | 0 | 642 | 2 |
| submissions | 2 | 0 | 610 | 2 |
| test_cases | 3 | 0 | 408 | 1 |
| users | 2 | 0 | 69 | 5 |

PostgreSQL and `pg_dump`, `pg_restore`, and `pg_dumpall` are version **16.16**. The original database is UTF8 with libc locale `en_US.utf8` for collation and ctype. Both the application connection and the container backup operator authenticated as its owner. The source was 9,198,615 bytes at inspection.

Alembic has one head, `c81b27e5d904`. The original upgrade path is:

```text
e8f4a6c2b901 → f31a9d8c2b74 → b7d1c9a4e6f2 → d21a6c8f4b30 → f12c9a73b5e1 → c81b27e5d904
```

These revisions add escalation, human review, aggregation approvals and versions, immutable final grades, and releases. Rehearse on a full data restore at the original revision. The schema-only copy and stamp used for `grading_e2e_test` did not exercise this migration chain.

## Later authorized execution

Quiesce application writes and workers on `grading_db` before the backup. Keep the source quiesced through data comparison. Use an existing, access-controlled **encrypted backup folder outside the workspace and Docker volume**. The archive contains application data, account hashes and private evidence. Keep a second restricted off-host copy and record the SHA-256 checksum separately. These commands were prepared but not run.

### 1. Full backup and transfer verification

```powershell
Set-Location 'D:\grading-system-main\backend'
$python = 'D:\grading-system-main\.venv\Scripts\python.exe'
$vault = (Resolve-Path -LiteralPath (Read-Host 'Existing encrypted backup folder')).Path
$backup = Join-Path $vault ('grading-db-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $backup -ErrorAction Stop | Out-Null
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
& icacls $backup /inheritance:r /grant:r ("*$sid" + ':(OI)(CI)F') | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Failed to protect backup directory.' }

function Invoke-PgShell([string]$scriptText) {
    $encoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes(($scriptText -replace "`r", '') + "`n"))
    & docker exec grading-postgres sh -c "echo $encoded | base64 -d | sh -eu"
    if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL container command failed.' }
}
function New-PgStagingDirectory {
    $path = & docker exec grading-postgres mktemp -d
    if ($LASTEXITCODE -ne 0 -or $path -notmatch '^/tmp/tmp\.[a-zA-Z0-9]+$') { throw 'Unexpected staging directory.' }
    return $path
}
$tmp = New-PgStagingDirectory
try {
    $script = @'
role=${POSTGRES_USER:-postgres}
export PGOPTIONS='-c default_transaction_read_only=on -c statement_timeout=60000'
query() { psql -X -w -At -v ON_ERROR_STOP=1 -U "$role" -d grading_db -c "$1"; }
[ "$(query 'SELECT current_database()')" = grading_db ]
[ "$(query 'TABLE alembic_version')" = e8f4a6c2b901 ]
[ "$(query "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid()")" = 0 ]
[ "$(query "SELECT (SELECT count(*) FROM objective_grading_runs WHERE status IN ('QUEUED','RUNNING')) + (SELECT count(*) FROM llm_grading_runs WHERE status IN ('QUEUED','RUNNING')) + (SELECT count(*) FROM grading_experiments WHERE status='RUNNING')")" = 0 ]
pg_dump -w -U "$role" --format=custom --lock-wait-timeout=5s --file=__TMP__/grading_db.dump grading_db
pg_restore --list __TMP__/grading_db.dump > __TMP__/archive-toc.txt
pg_dumpall -w -U "$role" --globals-only --no-role-passwords --file=__TMP__/globals.sql
'@
    Invoke-PgShell ($script.Replace('__TMP__', $tmp))
    foreach ($file in 'grading_db.dump','archive-toc.txt','globals.sql') {
        $local = Join-Path $backup $file
        & docker cp "grading-postgres:$tmp/$file" $local
        if ($LASTEXITCODE -ne 0) { throw "Backup copy failed for $file." }
        $remote = & docker exec grading-postgres sha256sum "$tmp/$file"
        if ($LASTEXITCODE -ne 0) { throw "Container checksum failed for $file." }
        $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $local).Hash
        if (($remote -split '\s+')[0] -ine $hash) { throw "Backup transfer mismatch for $file." }
        Set-Content -Encoding ascii -LiteralPath "$local.sha256" -Value $hash
    }
} finally {
    Invoke-PgShell "rm -f $tmp/grading_db.dump $tmp/archive-toc.txt $tmp/globals.sql; rmdir $tmp"
}
```

### 2. Restore the verified archive into a fresh database

Continue in the same terminal. The restore retains archived object ownership and grants using the existing cluster roles. The globals file is a recovery reference and is not applied to the running cluster.

```powershell
$archive = Join-Path $backup 'grading_db.dump'
$hash = (Get-Content -LiteralPath "$archive.sha256" -Raw).Trim()
if ($hash -notmatch '^[0-9A-Fa-f]{64}$' -or (Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash -ine $hash) {
    throw 'Backup checksum verification failed.'
}
$tmp = New-PgStagingDirectory
try {
    & docker cp $archive "grading-postgres:$tmp/grading_db.dump"
    if ($LASTEXITCODE -ne 0) { throw 'Backup staging failed.' }
    $remote = & docker exec grading-postgres sha256sum "$tmp/grading_db.dump"
    if ($LASTEXITCODE -ne 0 -or ($remote -split '\s+')[0] -ine $hash) { throw 'Staged checksum mismatch.' }
    $script = @'
role=${POSTGRES_USER:-postgres}
exists=$(psql -X -w -At -v ON_ERROR_STOP=1 -U "$role" -d postgres -c "SELECT count(*) FROM pg_database WHERE datname='grading_migration_rehearsal'")
[ "$exists" = 0 ] || { echo 'Rehearsal database already exists; stopped.'; exit 1; }
createdb -w -U "$role" --template=template0 --encoding=UTF8 --locale-provider=libc --lc-collate=en_US.utf8 --lc-ctype=en_US.utf8 grading_migration_rehearsal
pg_restore -w -U "$role" --exit-on-error --single-transaction --dbname=grading_migration_rehearsal __TMP__/grading_db.dump
'@
    Invoke-PgShell ($script.Replace('__TMP__', $tmp))
} finally {
    Invoke-PgShell "rm -f $tmp/grading_db.dump; rmdir $tmp"
}
```

If restore fails, capture the partial state and actual revision before planning recovery. The command refuses an existing rehearsal database.

### 3. Verify restored data and rehearse the upgrade

The comparison reads both databases without displaying rows. It compares every original application table by row count and content digest, projecting onto legacy columns after migration. The target is checked through live authenticated connections before any migration.

```powershell
$compare = @'
import sys
from dotenv import dotenv_values
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
try:
    url = make_url(dotenv_values("../.env")["DATABASE_URL"])
    source, target = "grading_db", "grading_migration_rehearsal"
    old = "e8f4a6c2b901"
    after = sys.argv[1] == "after"
    expected = "c81b27e5d904" if after else old
    opts = {"connect_timeout": 5, "options": "-c default_transaction_read_only=on -c statement_timeout=5000"}
    with create_engine(url.set(database=source), connect_args=opts).connect() as s, create_engine(url.set(database=target), connect_args=opts).connect() as t:
        for db, identity in ((s, (source, old)), (t, (target, expected))):
            if db.execute(text("SELECT current_database(),version_num FROM public.alembic_version")).all() != [identity]:
                raise ValueError("Unexpected database identity or revision")
        tables = set(inspect(s).get_table_names(schema="public")) - {"alembic_version"}
        target_tables = set(inspect(t).get_table_names(schema="public")) - {"alembic_version"}
        additions = {"escalation_cases", "escalation_audit_events", "escalation_review_events",
                     "escalation_review_submissions", "grade_aggregation_approvals", "final_grades", "grade_releases"}
        if target_tables != (tables | additions if after else tables):
            raise ValueError("Unexpected table inventory")
        quote = s.dialect.identifier_preparer.quote_identifier
        for table in sorted(tables):
            columns = ", ".join(quote(c["name"]) for c in inspect(s).get_columns(table, schema="public"))
            sql = text(f"SELECT count(*), md5(coalesce(string_agg(h, ',' ORDER BY h), '')) FROM (SELECT md5(to_jsonb(r)::text) AS h FROM (SELECT {columns} FROM public.{quote(table)}) r) rows")
            if s.execute(sql).one() != t.execute(sql).one():
                raise ValueError(f"Legacy row comparison failed for {table}")
        if after:
            for table in additions:
                if t.scalar(text(f"SELECT count(*) FROM public.{quote(table)}")):
                    raise ValueError(f"Unexpected migration-created data in {table}")
            triggers = set(t.execute(text("SELECT tgname FROM pg_trigger WHERE tgenabled='O' AND tgrelid IN ('public.final_grades'::regclass, 'public.grade_releases'::regclass)")).scalars())
            if not {"immutable_final_grades", "immutable_grade_releases"} <= triggers:
                raise ValueError("Missing immutability triggers")
        print(f"Verified {len(tables)} legacy tables at {target} revision {expected}")
except ValueError as error:
    raise SystemExit(str(error))
except Exception:
    raise SystemExit("Read-only rehearsal verification failed")
'@
$compare | & $python -B - before
if ($LASTEXITCODE -ne 0) { throw 'Restored data did not match. Stop.' }

$target = & $python -B -c "from dotenv import dotenv_values; from sqlalchemy.engine import make_url; print(make_url(dotenv_values('../.env')['DATABASE_URL']).set(database='grading_migration_rehearsal').render_as_string(hide_password=False))"
if ($LASTEXITCODE -ne 0 -or -not $target) { throw 'Could not derive rehearsal URL.' }
$previousDb = [Environment]::GetEnvironmentVariable('DATABASE_URL', 'Process')
$previousPgOptions = [Environment]::GetEnvironmentVariable('PGOPTIONS', 'Process')
try {
    $env:DATABASE_URL = $target.Trim()
    $env:PGOPTIONS = '-c lock_timeout=5000 -c statement_timeout=60000'
    & $python -B -m alembic current
    if ($LASTEXITCODE -ne 0) { throw 'Could not read rehearsal revision.' }
    & $python -B -m alembic upgrade c81b27e5d904
    if ($LASTEXITCODE -ne 0) { throw 'Rehearsal upgrade failed. Inspect actual revision.' }
    & $python -B -m alembic current
    if ($LASTEXITCODE -ne 0) { throw 'Could not read upgraded revision.' }
    $compare | & $python -B - after
    if ($LASTEXITCODE -ne 0) { throw 'Post-upgrade preservation check failed.' }
    & $python -B -m alembic check
    if ($LASTEXITCODE -ne 0) { throw 'Schema drift or Alembic check failure. Record the result.' }
} finally {
    [Environment]::SetEnvironmentVariable('DATABASE_URL', $previousDb, 'Process')
    [Environment]::SetEnvironmentVariable('PGOPTIONS', $previousPgOptions, 'Process')
    Remove-Variable target, previousDb -ErrorAction SilentlyContinue
}
```

## Risks and rollback

New foreign keys, unique constraints, and indexes can expose legacy conflicts or create lock contention. Measure rehearsal timing, verify application authentication and permissions, and review any drift before cutover. The migrations add the finalization and release schema without converting old runs into released grades.

Plan rollback around a verified full restore and a compatible application build. A downgrade drops grade and release tables. If a future upgrade fails, keep writes stopped and verify the actual revision before choosing recovery. A pre-upgrade backup cannot recover post-backup writes. Agree on the recovery point and retention before accepting traffic.

A same-cluster rehearsal does not establish off-host restore time or point-in-time recovery. Rehearse disaster recovery with compatible locale, roles, tablespaces, and approved secret provisioning. Production service rollout, worker operation, backup retention, monitoring, and endpoint exposure remain outstanding. POSIX-specific execution checks remain deferred.

Phase 14E.1 performed only inspection and runbook preparation. It created no backup or rehearsal database, and ran no migration.

