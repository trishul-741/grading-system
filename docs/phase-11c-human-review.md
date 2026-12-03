# Phase 11C: Authorized live human review

## Contract

The workflow contract is `human-review-11c-v1`, defined in
[`backend/app/reliability/human_review.py`](../backend/app/reliability/human_review.py).
It records one structured human-review outcome per eligible Phase 11B case:

- `EVIDENCE_SUFFICIENT`
- `EVIDENCE_INSUFFICIENT`
- `INCONCLUSIVE`

Every submitted outcome requires a nonempty reviewer rationale (1–4,000
characters). The outcome describes the reviewer’s evidence assessment only.
It is not a score, grade override, final-grade decision, or release
authorization. `RESOLVED` means only that the review workflow is complete.

The original Phase 11B case and its `CASE_CREATED` audit event remain
immutable. The current review state is derived from the ordered append-only
workflow-event stream; the original case status remains `OPEN`.

## Lifecycle and persistence

Allowed transitions are strictly sequential:

```text
OPEN → ASSIGNED → IN_REVIEW → REVIEW_SUBMITTED → RESOLVED
```

There is no reopening, reassignment, or second review submission. State
derivation rejects gaps, duplicate/out-of-order events, unsupported event
types, reviewer mismatches, and submission references without a valid matching
review record.

Migration `b7d1c9a4e6f2` follows `f31a9d8c2b74` and adds:

- `escalation_review_submissions`: one immutable review per escalation case,
  with reviewer, selected objective/LLM run IDs, required criterion IDs,
  outcome, rationale, decision contract version, and timestamp.
- `escalation_review_events`: append-only assignment, start, submission, and
  resolution events, each with a per-case sequence, actor, reviewer, optional
  review reference, and timestamp.

Foreign keys, check constraints, unique constraints, and indexes enforce
record references, the approved outcome/event vocabularies, one review per
case, and one event per lifecycle type and sequence. PostgreSQL triggers
reject direct `UPDATE` and `DELETE`; ORM guards provide corresponding
application-level protection. Review submission and `REVIEW_SUBMITTED` event
are inserted in the same transaction. Each other transition and its event are
also committed atomically. The case and submission rows are never updated by
this workflow.

## Authorization

- Listing, details, and audit history reuse existing assignment-staff read
  scope. Authorized TAs retain only the read access already granted by that
  contract; students are denied.
- Assigning, starting, submitting, and resolving require the existing
  assignment-manage permission (assignment-owning instructor or administrator).
- A reviewer must be an active instructor or administrator authorized to
  manage the assignment. TAs and students cannot be assigned.
- Only the explicitly assigned reviewer may start or submit. An authorized
  instructor/administrator may resolve a valid submitted review.
- Actor identity always comes from the authenticated session; request bodies
  cannot choose an actor.
- An out-of-scope assignment/case is concealed with the existing 404 behavior.

## Freshness and concurrency

Before every state-changing action, the trusted service locks the case and
available relevant assignment, submission, rubric, approved-test, selected
run, and run-result rows, then obtains a new Phase 10B persisted-evidence
assessment and a Phase 11A recommendation. It fails closed unless the current
recommendation, evidence outcome, reason codes, contract versions, and selected
run IDs still match the immutable Phase 11B case.

On PostgreSQL, the case row lock serializes workflow transitions; per-case
unique event constraints are a second guard against duplicate/conflicting
transitions. The workflow does not claim complete serialization against
concurrent rubric/test-case creation: existing editing paths do not share a
parent-row lock protocol, and row locks cannot prevent phantom inserts. A
detected incompatible snapshot is rejected, but a concurrent configuration
insert at the boundary of assessment/commit remains a documented limitation.
A future shared configuration-lock protocol or serializable transaction policy
is needed for a complete guarantee.

The repository’s normal Phase 11C tests use isolated SQLite. SQLite ignores
`SELECT FOR UPDATE`, so they validate transition ordering and uniqueness but
do not empirically establish PostgreSQL row-lock behavior. The migration is
not applied by this change.

## API

All routes require an authenticated user and send `Cache-Control: no-store`.
Response models expose only case identifiers, declarations, run identities,
reason codes, workflow history, and the human review record. They do not expose
submission source, prompts, credentials, or hidden test contents.

| Method and path | Purpose |
|---|---|
| `GET /assignments/{assignment_id}/escalation-cases` | List cases within authorized staff read scope |
| `GET /assignments/{assignment_id}/escalation-cases/{case_id}` | Read case and current derived workflow state |
| `GET /assignments/{assignment_id}/escalation-cases/{case_id}/audit` | Read case-creation and review event history |
| `POST /assignments/{assignment_id}/escalation-cases/{case_id}/assignment` | Assign an eligible reviewer (`reviewer_id`) |
| `POST /assignments/{assignment_id}/escalation-cases/{case_id}/start` | Assigned reviewer starts review |
| `POST /assignments/{assignment_id}/escalation-cases/{case_id}/review` | Assigned reviewer submits outcome and rationale |
| `POST /assignments/{assignment_id}/escalation-cases/{case_id}/resolve` | Authorized instructor/admin resolves a submitted review |

No endpoint assigns/releases a grade, changes submission status, creates a
review queue, or supports retries, reopening, or reassignment.

## Migration and tests

From `backend`, inspect the migration chain with:

```powershell
..\.venv\Scripts\python.exe -m alembic history
```

After review and explicit approval to migrate a target database, apply with:

```powershell
..\.venv\Scripts\python.exe -m alembic upgrade head
```

Do not run the upgrade against `grading_db` or another persistent database
without explicit approval. The migration has not been applied as part of
Phase 11C implementation.

Focused synthetic regression tests:

```powershell
..\.venv\Scripts\python.exe -m pytest -q tests\test_escalation_reviews.py tests\test_escalation_cases.py tests\test_escalation.py tests\test_evidence_sufficiency.py tests\test_evidence_integration.py
```

The isolated SQLite fixture creates schema from registered SQLAlchemy models;
it never connects to PostgreSQL or runs Alembic.

## Limitations

- No numerical marks, final-grade aggregation, grade release, student-facing
  feedback, or grading-worker changes are included.
- No reopening or reassignment policy exists. If an assigned reviewer becomes
  unavailable, the case remains unprogressable under this contract.
- `INCONCLUSIVE` is a terminal review outcome once resolved; no further
  adjudication or appeal policy is defined.
- PostgreSQL-specific trigger and row-lock execution still requires a separate
  approved isolated-database verification after migration.
- The experiment-only `HumanEvaluation` model is not used for live reviews.

See also [`human-escalation.md`](human-escalation.md) for Phases 11A and 11B.
