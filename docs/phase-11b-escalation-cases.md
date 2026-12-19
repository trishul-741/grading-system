# Phase 11B: Persistent escalation cases and audit history

Decision contract versions:

- Evidence: `evidence-sufficiency-10a-v1`
- Recommendation: `human-escalation-11a-v1`

The implementation is in
[`backend/app/services/escalation_service.py`](../backend/app/services/escalation_service.py)
and the dedicated SQLAlchemy models are in
[`backend/app/models/escalation.py`](../backend/app/models/escalation.py).
This service persists only human-review candidates. It does not expose an API,
change submission state, assign grades, or release grades.

## Assessment and case creation

`create_escalation_case` accepts an assignment ID, submission ID, explicit
required evidence sources, explicit required criterion IDs, and explicit
objective/LLM run IDs. It does not accept a Phase 10 assessment, Phase 11
recommendation, or caller-provided freshness claim.

The service:

1. Revalidates the live actor and assignment staff scope.
2. Confirms the submission belongs to the requested assignment and locks that
   submission row for the assessment transaction.
3. Calls the read-only Phase 10B adapter with the explicit declarations and run
   identities. Phase 10B verifies source/rubric/test snapshots, run ownership,
   completion state, and criterion evidence. It never chooses a latest attempt.
4. Calls Phase 11A internally with `assessment_is_current=True` for that newly
   computed assessment.
5. Persists only `HUMAN_REVIEW_CANDIDATE` decisions. Missing/pending grading,
   operational failures, sufficient evidence, unclassified insufficiency, and
   other recommendations are rejected.

Stale, incompatible, ambiguous, malformed, or unsupported evidence fails
closed. Numeric scores are not compared. The case stores IDs, explicit
declarations, contract versions, outcome, recommendation, and stable reason
codes only; it does not store source code, prompts, credentials, hidden tests,
or model evidence text.

## Schema and lifecycle

`escalation_cases` stores:

- Case, assignment, and submission IDs.
- Selected objective and LLM run IDs, when required/selected.
- Required source and criterion declarations.
- Evidence outcome, recommendation, reason codes, and both contract versions.
- An idempotency key, fixed initial `OPEN` status, creating actor, and timestamps.

`escalation_audit_events` stores a case reference, event type, actor, and event
timestamp. Phase 11B emits `CASE_CREATED` only. Case and audit rows are
append-only; ORM guards apply in SQLite tests and PostgreSQL triggers enforce
the same immutability in production. Foreign keys use restrictive deletion
behavior so deleting an assignment, submission, selected run, or actor cannot
silently erase case provenance.

There are no case update, close, reviewer-decision, grade-override, or
submission-status transition operations. `updated_at` is present for the
eventual lifecycle but is not changed by Phase 11B.

## Idempotency and transaction boundary

The service hashes a canonical JSON context containing assignment/submission
IDs, sorted required source and criterion declarations, selected run IDs,
outcome, recommendation, reason codes, and contract versions. The unique
database constraint `uq_escalation_case_idempotency` prevents duplicate cases
even under concurrent requests. Repeating the same eligible request returns
the existing matching case and does not add another audit row; a conflicting
context fails closed.

The case is flushed and its `CASE_CREATED` event is inserted before a single
database commit. A failure inserting the audit event rolls back the case too.
The service handles uniqueness races by reloading the matching case after
rollback.

## Authorization

Reads and creation use the existing `require_assignment_staff` contract:

- Assignment-owning instructors and administrators can access cases.
- TAs can access cases only for assignments where they have explicit TA
  membership; this does not expand their existing permissions.
- Students are denied internal case and audit access.
- Out-of-scope assignment identifiers remain concealed by the existing 404
  behavior.

There are no public routes in this phase. The service functions are
`create_escalation_case`, `get_escalation_case`, `list_escalation_cases`, and
`get_escalation_audit_history`.

## Migration and tests

Migration `f31a9d8c2b74` follows `e8f4a6c2b901`. The Phase 11B PostgreSQL
verification applied it only to the isolated `grading_test` database; the
original `grading_db` remained at `e8f4a6c2b901`. The Phase 11C migration
`b7d1c9a4e6f2` has not been applied to any database. Apply a migration only to
an explicitly selected environment after the normal database change approval:

```powershell
..\.venv\Scripts\python.exe -m alembic upgrade head
```

From `backend`, run the focused persistence and decision regressions with the
normal pytest configuration:

```powershell
..\.venv\Scripts\python.exe -m pytest -q tests\test_escalation_cases.py tests\test_escalation.py tests\test_evidence_integration.py tests\test_evidence_sufficiency.py
```

The tests use the in-memory SQLite fixture. They do not connect to the
configured grading database or apply migrations.

## Limitations and Phase 11C

- Freshness is assessed inside one service transaction, and the submission row
  is locked. Existing rubric/test editing workflows do not share an
  escalation-specific lock protocol; this service does not claim
  serializable protection against every concurrent assignment configuration
  edit.
- Case lifecycle and live human-review behavior are now implemented by
  [`phase-11c-human-review.md`](phase-11c-human-review.md). Phase 11C derives
  workflow state from separate append-only records and leaves these original
  case rows `OPEN` and immutable.
- Cases and audit events prevent deletion of their referenced grading context.
  A retention or archival policy has not been specified.
- Neither phase authorizes grade changes or release. Any such action needs its
  own approved decision, role, audit, and transaction contract.
