# Phase 10A: Evidence sufficiency contract

Contract version: `evidence-sufficiency-10a-v1`, implemented by
[`backend/app/reliability/evidence.py`](../backend/app/reliability/evidence.py).

## Input and output

Call `assess_evidence` with a non-empty `required_sources` sequence containing
only `OBJECTIVE` and/or `LLM`, plus an `evidence_by_source` mapping. Only
declared sources affect the result. A required source absent from the mapping
is reported as `INSUFFICIENT_EVIDENCE`; evidence for a valid but undeclared
source is ignored.

Each supplied run record includes its source, existing run status, failure
category when applicable, expected item IDs, and source-specific item records.
Item identifiers accept UUIDs from the existing snapshot columns or synthetic
non-empty strings.
Completed runs must contain exactly one valid result for each expected item.
Objective student outcomes such as `WRONG_ANSWER` are completed grading
evidence; system errors, skipped results, pending results, missing results, and
unexpected results cannot establish sufficiency.

LLM criterion records carry the existing `evidence_sufficient` flag and an
explicit caller-provided `required` boolean. A false flag is always reported as
a criterion insufficiency, but affects the source outcome only when that
criterion is explicitly required. This flag is evidence availability, not a
probability or confidence estimate.

The result contains the contract version, overall and per-source outcomes,
reason codes, and criterion-level insufficiencies. It does not contain a final
grade, numeric confidence, or human-review decision.

## Outcomes and precedence

- `SUFFICIENT_EVIDENCE`: every declared source has a complete, valid completed
  run, and every explicitly required LLM criterion is marked sufficient.
- `INSUFFICIENT_EVIDENCE`: a required source is missing, queued, running,
  incomplete, cancelled, not gradeable, has a recognized but unmapped failure
  category, or has an explicitly required criterion with insufficient evidence.
- `OPERATIONAL_FAILURE`: at least one required source reports a category in the
  explicit mapping below. This takes precedence over insufficiency from other
  required sources; per-source decisions retain the details.
- `CONFLICTING_EVIDENCE`: reserved; never emitted by this contract. Numeric
  score differences are not compared.

Malformed records, unsupported statuses/categories, and inconsistent completed
runs raise `ValueError` rather than becoming a grading disagreement.

## Operational failure mapping

Objective run categories:

| Category | Reason for mapping |
|---|---|
| `INFRASTRUCTURE` | Explicit execution infrastructure error |
| `CAPACITY` | Explicit execution-capacity error |
| `PERSISTENCE` | Objective worker reports persistence failure |

LLM run categories:

| Category | Reason for mapping |
|---|---|
| `PROVIDER_AUTHENTICATION` | Explicit provider authentication failure |
| `PROVIDER_TIMEOUT` | Explicit provider timeout |
| `PROVIDER_RATE_LIMIT` | Explicit provider rate limit |
| `PROVIDER_UNAVAILABLE` | Explicit provider unavailability |
| `PERSISTENCE` | LLM worker reports persistence failure |

Known but unmapped categories fail closed as insufficient evidence. In
particular, `INVALID_RESPONSE` is reported as a response-validation failure,
not an operational failure; generic provider, configuration, interruption,
ownership, and internal-error categories are not guessed to be infrastructure
failures.

## Existing source contracts

- Objective statuses and test outcomes:
  [`backend/app/grading/enums.py`](../backend/app/grading/enums.py)
- Execution error categories:
  [`backend/app/execution/models.py`](../backend/app/execution/models.py)
- Objective worker maps system errors, capacity failures, cancellations,
  persistence failures, configuration changes, and internal errors to run
  statuses/categories:
  [`backend/app/grading/worker.py`](../backend/app/grading/worker.py)
- LLM run statuses and criterion evidence storage:
  [`backend/app/models/llm_grading.py`](../backend/app/models/llm_grading.py)
- LLM provider failure categories and response-validation failure behavior:
  [`backend/app/llm_grading/worker.py`](../backend/app/llm_grading/worker.py)
- Provider error definitions:
  [`backend/app/llm_grading/errors.py`](../backend/app/llm_grading/errors.py)
- LLM evidence-availability validation:
  [`backend/app/llm_grading/validation.py`](../backend/app/llm_grading/validation.py)
- Evidence sufficiency is not confidence:
  [`backend/app/llm_grading/prompt.py`](../backend/app/llm_grading/prompt.py)

This contract intentionally does not introduce policy for score disagreement,
final-grade aggregation, escalation, or grade release.

## Phase 10B: Read-only persisted-record adapter

The adapter in
[`backend/app/reliability/evidence_integration.py`](../backend/app/reliability/evidence_integration.py)
converts explicitly selected persisted grading runs to the Phase 10A input
contract. It invokes `assess_evidence` unchanged and performs no database
writes.

Call `assess_persisted_evidence` with a SQLAlchemy session, a submission UUID,
an explicit non-empty `required_sources` declaration (`OBJECTIVE`, `LLM`, or
both), and an explicit `required_criteria` sequence of criterion UUIDs. Supply
`objective_run_id` and/or `llm_run_id` for each selected source. A required
source without a run ID is reported by Phase 10A as missing evidence. A supplied
ID that does not resolve or does not belong to the requested submission raises
`ValueError`.

The return value contains the unchanged Phase 10A `EvidenceDecision` and the
exact `(source, run_id)` selections, including `None` for an unselected source.
Decision reason codes are preserved. The adapter may additionally report
`OBJECTIVE_RUN_ID_REQUIRED` or `LLM_RUN_ID_REQUIRED` when exactly one persisted
attempt exists but was not selected, and `*_RUN_SELECTION_AMBIGUOUS` when
multiple attempts exist. No prompt, source code, evidence text, provider
credentials, numeric score, or final grade is included in the output.

### Identity, compatibility, and selection

- The adapter loads only caller-selected run IDs. It never uses a latest-run
  query or chooses between attempts. If multiple attempts exist and the caller
  selects none, the required source remains missing.
- Every selected run must belong to the specified submission and assignment,
  match the current submission source hash, and use the current assignment
  language.
- An LLM record's frozen assignment snapshot must match the current assignment
  fields used when creating the run. Its rubric digest is recomputed and
  verified; its criterion snapshot must exactly match the current LLM rubric.
  Stale or malformed snapshots are rejected.
- An objective record's frozen approved test IDs, inputs, expected outputs, and
  visibility must match the current approved test suite. Its result counts,
  pass/fail counts, assignment/submission identities, source hash, and language
  are checked.
- Required criteria must be UUIDs in the current and selected frozen LLM
  rubric. Criteria not listed in `required_criteria` remain non-required.
- All database reads disable autoflush; the adapter performs no writes,
  commits, or status changes. Existing isolated SQLite test fixtures are used
  for integration tests; the primary grading database is not used.
- To avoid flushing or overwriting caller-owned pending edits, the adapter
  rejects a SQLAlchemy session with uncommitted new, dirty, or deleted objects.

Objective runs do not persist a frozen assignment-description or rubric
snapshot. The adapter can verify objective assignment identity, language,
source, and the complete frozen test-case evidence available on the run, but it
cannot establish historical assignment-description compatibility for an
objective-only run. No policy is inferred to fill the missing objective
snapshot.

### Tests

From `backend`, run:

```powershell
..\.venv\Scripts\python.exe -m pytest -q tests\test_evidence_integration.py tests\test_evidence_sufficiency.py
```

The tests use `backend/tests/conftest.py`'s in-memory SQLite fixture. They do
not connect to PostgreSQL, run migrations, or invoke a live LLM provider or
code executor.

### Future Phase 11 use

Phase 11 may consume the `EvidenceDecision` and selected run identities as
inputs to a separately approved escalation policy. This adapter does not
trigger review or determine whether a human must review a decision; those
policies remain for Phase 11. It also does not assign grades or interpret
numeric differences.
