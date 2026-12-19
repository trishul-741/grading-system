# Phase 11A: Human escalation recommendation contract

Contract version: `human-escalation-11a-v1`, implemented by
[`backend/app/reliability/escalation.py`](../backend/app/reliability/escalation.py).
This is a pure recommendation engine. It consumes the Phase 10B
`PersistedEvidenceAssessment`, preserves its Phase 10 decision and selected run
identities, and does not create review records, retry grading, change submission
status, or assign/release a grade.

## Input and freshness

Call `recommend_escalation(assessment, assessment_is_current=...)`. The input
must be the Phase 10B `PersistedEvidenceAssessment` with the supported
`evidence-sufficiency-10a-v1` decision contract, consistent source decisions,
reason codes, and selected run IDs. `assessment_is_current` is mandatory and
must be a boolean. A false value yields `REASSESS_REQUIRED`; malformed,
incompatible, or unsupported assessment shapes raise `ValueError`.

The Phase 10B result has no timestamp or independent freshness token. Therefore
the caller must obtain it from a fresh read-only Phase 10B assessment and attest
that it remains current. Phase 11A cannot detect an intervening database update
from the assessment object alone. Callers must rerun Phase 10B after relevant
grading-record changes. Phase 10B's stale/incompatible record checks remain
authoritative for that fresh read.

## Actions

| Action | Meaning |
|---|---|
| `NO_ESCALATION` | Evidence policy found sufficient evidence. This does not authorize grading or release. |
| `GRADING_WORK_REQUIRED` | A required source is missing. No job is automatically enqueued. |
| `WAIT_FOR_GRADING` | A required run is queued or running. No review is automatically created. |
| `RUN_SELECTION_REQUIRED` | One or more attempts exist but a caller did not select the run ID, or selection is ambiguous. |
| `HUMAN_REVIEW_CANDIDATE` | Grading completed, but explicitly required LLM criterion evidence is insufficient. This is a recommendation only. |
| `TECHNICAL_INTERVENTION` | Phase 10 classified an operational failure. This does not automatically retry the job. |
| `CLASSIFICATION_REQUIRED` | Terminal insufficiency has no approved human-review or pending-work route. Further explicit policy/classification is required. |
| `REASSESS_REQUIRED` | The caller did not attest that the Phase 10 assessment is current. |

If active/missing work and a completed criterion insufficiency coexist, the work
or run-selection action takes precedence; a human-review candidate is not raised
while required evidence is still missing or pending. Operational failure routes
to technical intervention. Other terminal insufficiencies, including response
validation failure, cancellation, not-gradeable runs, and unmapped categories,
fail closed to `CLASSIFICATION_REQUIRED`, not a human grading review.
`CONFLICTING_EVIDENCE` remains unsupported and is rejected.

Every output carries the Phase 10 evidence outcome, selected run identities,
the Phase 10 reason codes, selection reason codes, criterion reason codes, and
an additional Phase 11A recommendation reason code. Only stable codes and UUIDs
are returned—never source, prompts, credentials, or hidden test data.

## Existing review facilities and limits

The repository already has authenticated, assignment-scoped human annotations
for **reliability experiments**:
[`human_evaluation_service.py`](../backend/app/services/human_evaluation_service.py),
[`human_evaluations.py`](../backend/app/routers/human_evaluations.py), and
[`reliability.py`](../backend/app/models/reliability.py). Evaluations are
append-only and versioned; instructors/administrators adjudicate compatible,
independent submitted annotations. Those annotations are not student-grade
overrides and are not linked to this recommendation engine.

`ESCALATED` is an existing submission status, and workers preserve manual
`GRADED`/`ESCALATED` transitions, but there is no human-escalation queue or
service that moves a submission into that status. The engine does not use or
change it.

Run tests from `backend` using the active environment:

```powershell
..\.venv\Scripts\python.exe -m pytest -q tests\test_escalation.py tests\test_evidence_sufficiency.py tests\test_evidence_integration.py
```

Tests use synthetic records and the existing in-memory SQLite fixture. They do
not use the primary grading database, call a live provider, or run migrations.

## Phase 11B persistence

The persistent case and audit-history contract is documented in
[`phase-11b-escalation-cases.md`](phase-11b-escalation-cases.md). It creates
cases only for a fresh `HUMAN_REVIEW_CANDIDATE` assessment, under existing
assignment staff authorization. It does not expose routes, update submission
status, or assign or release grades.

## Phase 11C live review

The approved live-review outcomes, instructor/administrator-only transitions,
append-only workflow, authenticated APIs, and migration are documented in
[`phase-11c-human-review.md`](phase-11c-human-review.md). Phase 11C does not
reuse experiment-only `HumanEvaluation` records and does not assign or release
grades.
