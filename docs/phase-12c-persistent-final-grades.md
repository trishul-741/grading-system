# Phase 12C: Persistent final grades

## Approved policy

- Finalization requires an explicit authenticated action by the assignment-owning
  instructor or an administrator. Assigned TAs do not receive finalization
  authority.
- Only `SUBMITTED` submissions are eligible. Finalization leaves submission
  status unchanged.
- One immutable final-grade record is permitted per submission. Phase 12C does
  not implement correction or supersession.
- The canonical request fingerprint covers assignment, submission, and
  explicitly selected objective/LLM run IDs. An identical request returns the
  existing record; a different selection returns `409`.
- A final grade is a point-in-time decision. Later configuration changes do not
  alter or automatically invalidate the immutable record.
- Internal final-grade retrieval is limited to the assignment owner or an
  administrator. Students have no final-grade retrieval or release route.

## Eligibility and transaction boundaries

`POST /assignments/{assignment_id}/submissions/{submission_id}/final-grade/`
accepts only explicit `objective_run_id` and `llm_run_id` values. It never
accepts percentages, evidence decisions, mapping approvals, freshness claims,
or human-review outcomes. Current mapping, configuration, selected runs,
Phase 10 evidence, and all applicable Phase 11 review history are reassessed
inside the finalization transaction.

The order is assignment lock, any existing final-grade row, rubric rows,
approved test rows, selected objective run, selected LLM run, submission,
selected result rows, then insertion of the final-grade record and its audit
snapshots. The existing worker, configuration, escalation, and review services
also acquire the assignment lock before dependent rows. No external execution
or provider request occurs inside finalization.

The Phase 12B public candidate operation still returns only an in-memory
candidate and rolls back its read transaction. Finalization calls the shared
trusted assessment path directly, retains its locks, and inserts the
final-grade record before committing. A candidate calculated earlier is never
accepted as finalization authority.

## Persistence and privacy

Revision `f12c9a73b5e1` follows `d21a6c8f4b30`. It adds `final_grades` with
decimal percentage, assignment/submission and selected-run identities,
approved mapping and configuration identity, aggregation/evidence versions,
numeric component and eligibility snapshots, request fingerprint, authenticated
actor, and server timestamp. Composite foreign keys tie the submission, runs,
and mapping approval to the same assignment and configuration. Unique/check
constraints enforce one final per submission, valid score range, required run
selection, version/hash formats, and bounded snapshots. ORM guards and a
PostgreSQL trigger reject updates and deletes. Existing submissions are not
backfilled.

Snapshots contain numeric summaries, contract versions, reason codes, and
applicable review identifiers/outcomes. They omit source code, hidden test
contents, LLM prompts, explanations, provider credentials, and review rationale.
There is no release field or student-facing response.

The finalization and retrieval routes use `Cache-Control: no-store`. Existing
submission and grading-run serializers are unchanged and do not add a final
grade field.

## Verification

Run the isolated unit/regression suites from `backend`:

```powershell
..\.venv\Scripts\python.exe -m pytest -q tests\test_objective_grading.py tests\test_llm_worker.py tests\test_llm_validation.py tests\test_evidence_sufficiency.py tests\test_evidence_integration.py tests\test_escalation.py tests\test_escalation_cases.py tests\test_escalation_reviews.py tests\test_grade_aggregation.py tests\test_grade_aggregation_service.py tests\test_authorization.py
```

Inspect the migration without applying it:

```powershell
..\.venv\Scripts\python.exe -m alembic heads
..\.venv\Scripts\python.exe -m alembic upgrade d21a6c8f4b30:f12c9a73b5e1 --sql
```

The offline SQL command emits SQL only; do not run `alembic upgrade` without
`--sql`. The migration was applied only to the authorized disposable database
`grading_concurrency_test`; neither `grading_db` nor `grading_test` was
migrated.

The permanent opt-in PostgreSQL tests and exact PowerShell reproduction steps
are in [phase-12c-postgres-verification.md](./phase-12c-postgres-verification.md).
They require explicit disposable-database configuration, verify the database
name and migration revision before writes, use bounded lock/test timeouts, and
observe distinct PostgreSQL backend PIDs and actual lock waits. SQLite tests
exercise service behavior but are not PostgreSQL concurrency verification.
