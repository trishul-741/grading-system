# Phase 13A: Student-safe feedback

## Approved disclosure policy

- Feedback is deterministic and uses only the immutable final percentage and,
  when selected, aggregate objective test counts.
- Student feedback does not include component scores, per-rubric marks, test
  identifiers, test inputs/expected outputs, compiler or execution output,
  model-generated explanations/suggestions, or human-review rationale.
- Objective summaries use only the completed passed/failed counts recorded by
  Phase 12C after its evidence checks. An operational/insufficient outcome in
  the immutable final-grade evidence snapshot is rejected; later run contents
  are not re-assessed or described as student mistakes.
- No new LLM/provider calls are made.
- Feedback is assembled when a future authorized release is performed and
  should be persisted atomically with that release. This phase only implements
  the pure feedback builder; it does not add a release model, route, or student
  access endpoint.

## Builder contract

[`build_student_safe_feedback`](../backend/app/services/student_feedback_service.py)
accepts an immutable `FinalGrade` and its explicitly selected objective and
LLM run records. It verifies assignment, submission, and run identities against
the final record, the sufficient-evidence snapshot, and component snapshot
consistency. The immutable final-grade snapshot is authoritative: the builder
does not reassess later run contents, status, or configuration. It never
chooses a latest run or recalculates the finalized score.

The output includes an internal binding to the final grade and selected run
IDs, the final percentage, a fixed-template summary, and optional objective
passed/failed/total counts. It does not forward arbitrary persisted text, so
untrusted model text and raw execution evidence cannot become unsafe HTML or
unsupported feedback claims. A later student API must use a separate explicit
allowlist rather than serializing this internal snapshot directly.

Focused tests are in
[`test_student_feedback_service.py`](../backend/tests/test_student_feedback_service.py).
