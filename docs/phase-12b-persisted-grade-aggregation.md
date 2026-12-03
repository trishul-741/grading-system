# Phase 12B: Persisted grade-candidate integration

Phase 12B adapts trusted persisted grading records to the Phase 12A
calculation engine. It returns an in-memory candidate only; it does not persist
a final grade, change submission status, release grades, or expose candidates
through a student-facing API. The numeric formula and precision policy remain
the approved Phase 12A policy in [the Phase 12A contract](phase-12a-grade-aggregation.md).

## Mapping approval

An assignment manager (the existing owner-instructor or administrator scope)
must explicitly map every current rubric criterion to its source. At most one
`TEST` criterion is supported, and it must map the complete approved objective
test suite. `LLM` criteria map only to their persisted criterion results.
`HYBRID`, duplicate, unknown, incomplete, and incompatible mappings are
rejected. Criterion names, descriptions, test names, and model output are not
used to infer mappings.

Each criterion also requires explicit semantic-scope identifiers and a
statement. Duplicate scope identifiers are rejected, and an authorized
assignment manager must explicitly confirm that the scopes do not overlap.
That confirmation is an auditable approval, not an automated proof of semantic
truth. The approval records its actor, timestamp, configuration version,
configuration fingerprint, policy version, and mapping snapshot. Approval
records are append-only and cannot be updated or deleted through the ORM; the
PostgreSQL migration adds database triggers for the same invariant.

Existing assignments are not backfilled or automatically approved. Existing
grading runs use configuration version zero and cannot be treated as evidence
for a newly approved version.

## Candidate eligibility

`calculate_persisted_grade_candidate` requires explicit assignment, submission,
objective-run, and LLM-run identities. It derives required sources and
criteria from the current approved mapping; it never chooses a latest run or
accepts client-supplied scores, weights, evidence decisions, or freshness
claims.

Eligibility requires:

- assignment-scoped staff authorization and a published or closed assignment;
- the current immutable mapping approval and matching configuration
  fingerprint/version;
- selected runs belonging to the specified submission and assignment, with
  current source hash, language, rubric, and approved-test snapshots;
- Phase 10B persisted evidence assessment to return
  `SUFFICIENT_EVIDENCE`;
- complete, consistent numeric source results accepted by the Phase 12A
  calculator; and
- no applicable unresolved, insufficient, or inconclusive human-review
  finding.

An applicable `EVIDENCE_SUFFICIENT` review clears only its matching review
blocker. It does not replace Phase 10 evidence sufficiency or provide a numeric
score. A new selected run does not erase adverse review findings on another
retained selected source run. Human-review outcomes are never passed to the
calculator as numeric overrides.

Errors use stable reason codes and sanitized messages. Approval endpoints are
manager-scoped and return approval metadata only; no endpoint exposes a
candidate to students. Candidate assessment rolls back its read transaction
before returning.

## Configuration freshness and locking

The shared fence is a row lock on the assignment. Candidate assessment and
configuration changes acquire it before reading/changing relevant configuration.
The relevant service paths are:

- `assignment_service.py`: updates to description, constraints, language,
  input format, and output format advance the version; publication validates
  configuration under the same assignment lock.
- `rubric_service.py`: create, update, and delete acquire the lock and advance
  the version.
- `test_case_service.py`: all mutations acquire the lock. Creating a draft
  does not alter the approved suite; approval/rejection/deletion and edits or
  validation that remove an already-approved test advance the version as
  applicable.
- `objective_grading_service.py` and `llm_grading_service.py`: enqueue acquires
  the assignment lock and snapshots its current version.
- `grade_aggregation_service.py`: approval and candidate assessment acquire
  the same lock. Candidate assessment then locks rubric and approved-test
  rows, selected objective then LLM run rows, the submission, and selected
  result rows.
- `escalation_service.py`: escalation-case creation acquires the assignment
  lock before the submission and inserts the immutable case while holding it.
- `escalation_review_service.py`: review transitions acquire the assignment
  lock before case, event, submission, rubric, test, run, and result rows.

The assignment row is the common serialization point, so these workflows do
not concurrently hold their downstream lock sets for the same assignment.
Review transitions and case creation must acquire this lock before their case
or submission locks; candidate assessment holds it while checking the
append-only case and event history.
Candidate assessment is read-only and releases all locks by rolling back.
Version and fingerprint checks fail closed if configuration changed or lacks
a current approval. A configuration change followed by reapproval still
requires new grading runs at the new version.

This protocol protects the listed application service paths only. Direct SQL,
other tools, or future mutation code that bypasses the assignment lock and
version increment can bypass the fence. Such write paths must participate
before they can be considered safe for Phase 12C.

## Migration and verification boundary

The additive Alembic revision is `d21a6c8f4b30`, parent
`b7d1c9a4e6f2`. It adds configuration versions to assignments and grading runs,
the immutable approval table, constraints, and PostgreSQL immutability
triggers. It has not been applied to any database as part of Phase 12B work.

SQLite tests validate service behavior and candidate contents but do not prove
PostgreSQL row-locking or phantom-insert protection. Before production
finalization, run controlled PostgreSQL tests on a disposable database for:

1. candidate assessment racing with rubric creation/update/delete and approved
   test approval/edit/rejection/deletion, proving the assignment lock blocks
   the writer and that the resulting candidate either uses the complete
   pre-change configuration or rejects/reassesses after the change;
2. two concurrent configuration mutations, confirming serialized version
   increments and no approval/version collision;
3. candidate assessment racing with objective and LLM enqueue/completion,
   verifying explicit run identities and version checks under overlapping
   transactions;
4. candidate assessment racing with escalation review transitions, verifying
   that no unresolved or adverse review can be missed; and
5. trigger rejection of approval UPDATE/DELETE, plus approval uniqueness and
   configuration-version constraints.

Do not treat these tests as resolving the separate known limitation for
concurrent rubric/test-case editing unless the write-path race is explicitly
covered. Phase 12C must revalidate all evidence and configuration immediately
before any persistent finalization.

The approved Phase 12C finalization policy, persistent record, API, and
verification boundary are documented in
[the Phase 12C final-grade contract](phase-12c-persistent-final-grades.md).
