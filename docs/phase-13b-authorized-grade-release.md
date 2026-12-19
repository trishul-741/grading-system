# Phase 13B: Authorized Grade Release

Phase 13B adds explicit, persistent grade release on top of the immutable
Phase 12C final grade and the deterministic Phase 13A feedback builder. A
release is never automatic; it cannot be withdrawn, corrected, or superseded.

## Release contract

An assignment owner instructor or an administrator can explicitly release a
specific final-grade ID through:

```text
POST /assignments/{assignment_id}/submissions/{submission_id}/final-grade/release
{"final_grade_id": "..."}
```

The request contains no score, feedback, eligibility, actor, or timestamp
fields. The service rechecks current authorization, locks the assignment, and
verifies that the final grade belongs to the requested assignment and
submission. An identical authorized retry returns the existing release. A
different final-grade identity conflicts. A new release requires `SUBMITTED`
status and atomically changes it to `GRADED`.

The release record snapshots only the approved final percentage and aggregate
objective counts for eventual student display. Its bounded eligibility audit
contains selected evidence identities and applicable review states/outcomes,
never private reviewer rationale. Release responses to staff omit both
snapshots. Student retrieval is not part of Phase 13B.

Historical final grades remain releasable after grading-configuration changes;
the release path does not recalculate them from current configuration. Active
objective/LLM work, unresolved applicable review cases, adverse or inconclusive
review outcomes, malformed review history, and unsupported feedback evidence
block release. A later adverse review can therefore block release indefinitely:
grade correction and supersession are not supported.

New objective and LLM enqueue requests are rejected once a final-grade record
exists. Existing queued jobs are neither deleted nor processed by this change.
Objective worker completion uses a conditional submission-status update and
cannot overwrite `GRADED`.

## Lock order and transaction

The release transaction holds the shared assignment row lock first. For an
idempotent retry it next locks the existing release and the submission. For a
new release it next locks the final-grade row, submission, active objective
then LLM runs, applicable escalation cases, their review events/submissions,
and selected objective then LLM runs. At most 50 applicable cases are
processed; larger histories fail closed. Feedback construction, release
insertion, and the `SUBMITTED` → `GRADED` transition all occur before the same commit.
Failures roll back the entire operation. The release service makes no external
provider or execution calls and reads no current grading configuration for
historical eligibility.

The assignment lock serializes release with finalization, enqueue, worker
claim/completion, configuration changes, escalation creation, and human-review
transitions. Workers release database locks before external grading work; an
active `RUNNING` record remains visible and blocks release.

## Migration and verification

Migration `c81b27e5d904` is additive and follows `f12c9a73b5e1`. It adds a
composite final-grade identity constraint, the immutable `grade_releases`
table, uniqueness per final grade and submission, and a PostgreSQL
UPDATE/DELETE trigger. It does not backfill or release existing final grades.
The migration has not been applied to any database.

Phase 13D must verify PostgreSQL concurrency for: two identical release
requests; conflicting final-grade IDs for one submission; release racing
finalization; release racing objective/LLM enqueue; release racing worker
claim and completion; release racing escalation-case creation and review
transitions; release racing submission-status mutation; and rollback between
release insertion and status update. SQLite tests do not establish these
concurrency guarantees.
