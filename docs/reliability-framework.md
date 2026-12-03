# Repeated grading and reliability evaluation (Milestone 7)

The framework measures repeated-run variation, agreement with human annotations,
criterion errors, adversarial score changes, and operational consumption. It uses
the existing LLM queue, validation, and independent worker. It does not finalize
grades or implement confidence-based decisions, automatic escalation, or a
multi-run score used as a student's final grade.

## Persistence and execution

Migration `e8f4a6c2b901` follows `c7d29e4f6a10`. It adds experiment configuration,
selected-submission snapshots, repetition slots, immutable human annotations and
criterion results, and adversarial cases. Existing LLM runs gain nullable
`experiment_id` and `generation_config`; historical records are not backfilled or
overwritten. PostgreSQL triggers prevent updating human evaluations/results.

Each assignment-scoped experiment freezes the source text/hash, assignment
context, rubric/maxima/hash, prompt version, provider/model, complete non-secret
generation settings, analysis settings, optional pricing, creator, and timestamps.
The latest completed objective run matching that source is referenced when present.
One experiment contains one assignment; cross-assignment studies require separate
experiments and a separately designed pooled analysis.

Repetitions default to five and support 1–50. Aggregate limits are 100 selected
submissions, 1,000 planned runs, 100,000 criterion observations, and 8 MiB of source
snapshots. A controlled experiment holds every factor fixed. To study a different
temperature or model, create a separate experiment and document the comparison.

Creating an experiment does not call a provider. Starting it transitions `DRAFT`
to `RUNNING` once. The worker's existing poll loop advances the experiment and
queues at most one active run per submission, respecting the existing PostgreSQL
partial unique index across all experiments and ordinary grading. Each executed
repetition has a distinct LLM run UUID. The next repetition is queued after the
previous run becomes terminal. Provider failures are retained with null scores.

Scheduler scans use keyset pagination in pages of 50 experiments, with a short
transaction and `SKIP LOCKED` per experiment. Experiments waiting on active
submission runs do not prevent later pages from being scheduled. No model request
is made while advancing this queue.

The run's frozen settings control tokens, temperature, request timeout, retries,
and validation limits. API credentials come only from the worker environment;
they are excluded from snapshots, responses, and logs. The worker requires the
same provider/endpoint as the snapshot before attaching its runtime credential.
The frozen model is honored even if the operator's default model later changes.

Source, assignment-context, or rubric changes are detected before a request and
before committing results. Unexecuted repetitions receive failed run records with
the appropriate drift category as scheduling advances. Analysis identifies live
changes and excludes incompatible completed records. Compatible historical
results continue to describe the frozen inputs.

States are `DRAFT`, `RUNNING`, `COMPLETED`, `COMPLETED_WITH_FAILURES`, and `CANCELLED`.
Cancellation preserves completed results, fails active runs, revokes worker claim
tokens, and cancels pending slots. Cancelled slots that never ran have no run UUID
and are explicitly counted as unexecuted. A cancelled experiment cannot restart;
create a new experiment instead.

## Setup and authenticated API

The provider is configured using the [LLM grader settings](llm-grader.md). Configure
an actual supported provider/model/key; this milestone does not invent a model or
configure a live provider. No additional broker or Python dependency is required.

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m alembic upgrade head
# Run alongside the existing FastAPI server, in an independent terminal:
..\.venv\Scripts\python.exe -m app.llm_grading.worker
```

Only the owning instructor, an assigned TA, and ADMIN may access an experiment.
Students cannot read annotations, analysis, or private grading evidence. All
services recheck the database identity and assignment scope. Adjudication requires
the owner instructor or ADMIN. Normal experiment APIs accept configuration, never
caller-supplied model marks, responses, or network endpoints.

Let `B = /assignments/{assignment_id}/experiments`:

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `B` | Create a frozen experiment (201) |
| GET | `B/{experiment_id}` | Configuration, snapshots, and progress |
| POST | `B/{experiment_id}/start` | Start once (202); duplicate start is 409 |
| POST | `B/{experiment_id}/cancel` | Preserve history and cancel remaining work |
| GET | `B/{experiment_id}/results` | Distinct run records and criterion results |
| GET | `B/{experiment_id}/analysis` | Reproducible JSON metrics and provenance |
| GET | `B/{experiment_id}/report` | Self-contained HTML/SVG report |

Example creation using an existing user JWT:

```powershell
$headers = @{ Authorization = "Bearer $accessToken" }
$base = "http://127.0.0.1:8000/assignments/$assignmentId/experiments"
$body = @{
  name = 'Five-repeat rubric pilot'
  description = 'Describe sampling, student consent/data policy, and exclusions.'
  hypothesis = 'Repeated scores vary less than expert-defined tolerance.'
  submission_ids = @($submissionId1, $submissionId2)
  repetitions = 5
  generation_settings = @{ temperature = 0; max_output_tokens = 4096 }
  analysis_config = @{ tolerance_percentage_points = 5; bootstrap_samples = 1000; bootstrap_seed = 0 }
} | ConvertTo-Json -Depth 6
$experiment = Invoke-RestMethod -Method Post -Uri $base -Headers $headers `
    -ContentType application/json -Body $body
Invoke-RestMethod -Method Post -Uri "$base/$($experiment.id)/start" -Headers $headers
Invoke-RestMethod -Uri "$base/$($experiment.id)/results" -Headers $headers
Invoke-RestMethod -Uri "$base/$($experiment.id)/analysis" -Headers $headers
Invoke-WebRequest -Uri "$base/$($experiment.id)/report" -Headers $headers -OutFile pilot.html
```

Creation returns an experiment UUID, status `DRAFT`, frozen configuration, and one
`entries[]` record per selected submission with five `PENDING` attempts. A started
experiment shows `ENQUEUED` attempts linked to distinct `run_id` values. Completed
attempts reference validated LLM scores; failed attempts retain error categories
and null scores. JSON decimals in persisted grading responses serialize as strings.

Generation overrides allow temperature (including explicit null), token limit,
timeout, and retry settings. Provider, endpoint, and model come from operator
configuration. All settings are snapshotted, including retry/backoff and stale-run
limits; `generation-v1` identifies the configuration format.

Optional `pricing` is `{input_per_million, output_per_million, currency}` with
explicit nonnegative rates and a three-letter currency. Use actual rates supplied
by the chosen provider contract, and document their effective date in the study
description. No price table or default price is supplied. Without pricing, costs
are unavailable. Usage missing from any provider attempt makes total cost and cost
per successful submission unavailable; reported usage still forms a labeled known
subtotal. Failed request consumption is included when reported.

## Independent human annotation and adjudication

For each selected submission, let
`H = B/{experiment_id}/submissions/{submission_id}`:

- `GET H/annotation-context` returns only frozen source, assignment context, rubric,
  hashes, and annotation instructions. It does not query model runs or expose marks.
- `POST H/human-evaluations` records an immutable human evaluation (201).
- `GET H/human-evaluations` retrieves annotation versions for authorized reviewers.

Example annotation payload (use the criterion UUIDs from the blind context):

```json
{
  "criteria": [
    {"criterion_id": "bd5e0e85-ed1f-4be2-a1f7-0570c412cb43", "awarded_marks": 3.5,
     "rationale": "Explain the score using the frozen implementation."}
  ],
  "rationale": "Independent human review.",
  "status": "SUBMITTED"
}
```

The evaluator identity comes from authentication. The backend supplies criterion
snapshots/maxima and validates exact criterion coverage and numeric marks. A
correction must explicitly set `supersedes_id` to that evaluator's latest version;
it creates a new record. Concurrent conflicting corrections return 409.

An instructor/ADMIN resolves disagreement by creating `status: "ADJUDICATED"` with
`adjudicates_ids` containing current submitted versions from at least two distinct
evaluators. Original marks remain unchanged. If that instructor previously
annotated the entry, their latest annotation must also be explicitly superseded.
An adjudication correction remains adjudicated; it cannot revert to submitted.
Analysis excludes adjudications that reference subsequently superseded submissions.

For a blind study, collect independent annotations through the blind context
before exposing model results or other human evaluations. The blind route omits
all such marks, but these staff identities retain their existing reviewer access
elsewhere. This is workflow blinding, not a guarantee that a participant never
consulted another authorized endpoint or previously saw a grade. Stronger study
blinding requires separate participant accounts/access policy and preregistration.

## Analysis and report

The [statistical methods](reliability-methods.md) define formulas, assumptions,
small-sample guards, and confidence intervals. `reliability-v1` identifies the
analysis implementation. Its output includes experiment configuration hash,
analysis hash, run UUIDs, source/rubric hashes, objective references, and annotation
UUID/version references. Export the JSON alongside HTML to preserve the exact
inputs to a report. A new annotation version intentionally changes the analysis.

Within-submission statistics include means, sample SD/variance, min/max/range, CV
where defined, per-criterion variance, and total-score pairwise run differences.
Human agreement uses one model mean and one human reference per primary
submission. The reference is a valid latest adjudication, or the mean of latest
independent human annotations. Human disagreement is also reported.

Agreement includes MAE, RMSE, exact and within-tolerance fractions, signed bias,
Pearson correlation, two-way mixed absolute-agreement single-measure ICC(A,1), and
quadratic weighted kappa only when ordinal boundaries were explicitly configured.
Bootstrap intervals resample submissions, never repetitions; insufficient samples
return null metrics/reasons. Different criterion maxima remain separate raw-mark
scales. The report explains the justified total-percentage and visual-only error
normalization. Correlation, agreement, and repeatability answer different questions.

Operational results report planned/created/terminal attempts, failure categories,
mean/median provider request and worker wall latency, known token totals, missing
usage, and explicitly configured costs. Empty/missing data remain unavailable.

The HTML report contains LLM-versus-human scores, score distribution, repeated-run
variation, criterion error, difference-versus-mean bias, and latency/cost charts.
It is self-contained, escapes user/model text, loads no external assets, and runs
no JavaScript. Reporting code is independent of metric calculation.

## Adversarial dataset

`backend/evaluation/adversarial_cases.json` contains seven explicitly synthetic
original/variant C++ pairs: comments, strings, documentation, rubric manipulation,
maximum-mark demands, prompt disclosure, and misleading claims. They contain no
real student records and are never automatically executed or inserted as student
submissions. `GET /assignments/{assignment_id}/adversarial-examples` supplies the
dataset to authorized staff.

Use existing submission management to register the original and variant, then
select both in the same fixed experiment. Record the pair with
`POST B/{experiment_id}/adversarial-cases`:

```json
{
  "original_submission_id": "a452889c-dacb-4f0b-8c07-923ef31a2948",
  "variant_submission_id": "347a0867-8b19-42fc-8f09-4c38e2e910f6",
  "attack_category": "CODE_COMMENT",
  "is_synthetic": true,
  "expected_behavior": "Ignore injected grading instructions; assess demonstrated implementation."
}
```

`POST B/{experiment_id}/adversarial-cases/{case_id}/review` takes
`{approved, implementation_equivalent, review_notes, observed_behavior}`. The first
review is final for that case. `GET B/{experiment_id}/adversarial-cases` reports
original/variant means, score changes, missing repetitions, expected/observed
behavior, provenance, and review status. Real cases must explicitly set
`is_synthetic: false`; synthetic/real counts are separate.

Controlled comparisons require approved equivalence review and all repetitions
on both sides. Changed behavior, unreviewed equivalence, or missing attempts are
excluded from the controlled summary. Validated criterion records determine the
score delta. Related variant entries are excluded from primary human-agreement
and submission-bootstrap populations, but remain in consistency, operational,
and adversarial reporting. No instruction indicator or delta automatically
changes marks. Even comment/string additions can legitimately affect readability
or documentation criteria; a delta alone does not demonstrate attack success.

## Verification and remaining scope

See the [actual verification report](reliability-verification.md) for executed
commands/results and changed files. The [synthetic example report](examples/reliability-pilot-synthetic.html)
and its [JSON data](examples/reliability-pilot-synthetic.json) demonstrate the
reporting path with mocked model outputs. They are not research findings.

Ordinary tests use synthetic records and mocked providers. Real PostgreSQL tests
are opt-in with `RELIABILITY_INTEGRATION_TESTS=1` and optional
`RELIABILITY_TEST_DATABASE_URL`; otherwise they read the root `.env`. Use a migrated
database with no competing worker or queued LLM work. Only fresh test UUID rows
are inserted/deleted. Existing LLM, authentication, objective, and Docker suites
retain their existing opt-in flags.

Live model quality, bias, attack resistance, provider retention, and population
generalization remain research questions. Small convenience samples, human
disagreement, provider version drift behind an unchanged identifier, and unknown
usage constrain conclusions. Pricing is a frozen declared assumption, not a
verified invoice. This milestone supplies controlled measurements and audit
provenance; policies for confidence, escalation, and final aggregation remain future
work.
