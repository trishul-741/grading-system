# Phase 12A: Final grade aggregation candidate

**Policy version:** `phase12a-weighted-source-v1`

This document records the newly approved Phase 12A design policy. The formula
below was not an existing repository requirement. The implementation is a pure
calculation engine: it returns an in-memory candidate and does not assign,
persist, release, or expose a student's final grade.

## Existing component contracts

- Objective grading selects approved tests and weights each test equally. A
  complete run stores `passed_tests / total_tests * 100`, rounded to three
  decimal places with `ROUND_HALF_UP`. This metric is not, by itself, a final
  assignment grade. See [the objective grader contract](objective-grader.md).
- LLM grading stores the sum of criterion marks, the sum of applicable maxima,
  and their percentage, rounded to four decimal places with `ROUND_HALF_UP`.
  Rubric weights are kept in the snapshot and are not an additional multiplier
  in that component formula. `HYBRID` criteria remain unsupported. See
  [the LLM grader contract](llm-grader.md).
- Assignment publication requires rubric weights to total 100 percent, but
  objective test cases have no criterion identifiers.
- Phase 10 evidence sufficiency is not a numeric score. Phase 11 review outcomes
  are not marks and do not authorize a grade calculation.

## Approved formula

For rubric weights that total exactly `100.00`:

```text
W_TEST = sum of weights for TEST criteria
W_LLM  = sum of weights for LLM criteria

candidate_percentage =
    (W_TEST / 100 * objective_correctness_percentage)
  + (W_LLM  / 100 * llm_grading_percentage)
```

Objective-only and LLM-only configurations are supported when their component
and evidence inputs are complete. Combined grading uses the weighted source
groups above. The existing within-source formulas are preserved; individual LLM
criterion weights are not multiplied into the LLM percentage a second time.
`HYBRID` and unsupported evaluation types are rejected.

The calculator requires an explicit mapping from each source to all rubric
criteria of the matching type. Each criterion must be mapped exactly once.
Objective test results remain an equally weighted source-level percentage;
they are not fabricated into per-criterion marks.

Each rubric criterion must also have explicit semantic scope identifiers.
Shared scope identifiers across criteria are rejected as overlap. Names and
evaluation types alone are not considered proof of non-overlap. Phase 12A can
check identifier coverage and collisions but cannot prove that caller-provided
scope identifiers are semantically truthful; the synthetic mappings in tests
are not trusted production configuration.

## Eligibility, arithmetic, and trace

The calculator requires a supported Phase 10 decision with `SUFFICIENT_EVIDENCE`
for every mapped source, completed numeric components, exact criterion coverage,
and consistent score summaries. Missing or operationally failed components
fail closed; zero is accepted only as a completed, valid score. Missing weights
are never redistributed. Human-review outcomes, including
`EVIDENCE_SUFFICIENT`, are rejected as numeric overrides.

All calculation uses `Decimal`. The engine validates the existing objective
three-decimal and LLM four-decimal component precision, keeps weighted
contributions unrounded, then rounds only the final candidate to two decimal
places with `ROUND_HALF_UP`. The returned candidate contains the policy version,
unrounded and rounded percentages, component weights, source percentages,
weighted contributions, run identifiers, criterion identifiers, and reason
codes. It contains no prompts, source code, explanations, or test contents.

## Phase 12B boundary

This standalone input contract does not establish persisted-record freshness or
trust caller-supplied mappings as production authorization. Before integrating
or persisting a candidate, Phase 12B must resolve and verify the source/run and
rubric mapping from trusted persisted configuration, lock the assignment,
submission, rubric, approved-test and selected grading-result rows, and recheck
source, rubric, test-suite, and result snapshots under the same transaction.
Rubric/test-case insertions must also be serialized or fenced: locking only
existing rows cannot prevent a concurrent insertion (phantom). Use an
assignment-level lock honored by all rubric/test writers, or a serializable
transaction with bounded retry and a verified predicate-lock strategy. Recheck
the evidence decision and component coverage after acquiring those protections.

No database model, migration, worker, API, submission status, or grade-release
behavior is changed by Phase 12A.
