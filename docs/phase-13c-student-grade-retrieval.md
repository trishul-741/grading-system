# Phase 13C: Student-Facing Released Grades

Phase 13C adds read-only retrieval for authenticated students. It relies on the
immutable final-grade and release records introduced in Phases 12C and 13B; it
does not create releases, recalculate scores, or regenerate feedback.

## Endpoint

```text
GET /assignments/{assignment_id}/submissions/{submission_id}/released-grade
```

The route is available in FastAPI's generated OpenAPI/Swagger UI at `/docs`.
It requires the normal authenticated Bearer token and allows the student role
only. Ownership comes from the authenticated database user, never from a
request parameter. The query requires a matching submission, immutable final
grade, and release record for that assignment/submission pair.

Missing submissions, another student's submissions, cross-assignment identity
mismatches, unreleased final grades, and malformed release feedback all return
the same non-disclosing `404 {"detail":"Released grade not found"}` response.
`Submission.status == GRADED` is not treated as proof of release.
Authenticated non-student roles receive 403; unauthenticated requests receive
401.

## Response allowlist

The response schema is `StudentReleasedGradeResponse` in
`backend/app/schemas/student_grade.py`. It contains only:

- Assignment and submission IDs to identify the requested record.
- The immutable final percentage at two-decimal precision.
- Deterministic template feedback.
- Aggregate objective test counts and their fixed summary, when objective
  evidence is present. LLM-only grades return `objective_summary: null`.

The service validates the stored feedback snapshot against the immutable final
grade and the Phase 13A policy version before constructing the response. It
rejects unexpected fields, inconsistent counts or percentages, malformed
evidence, and non-template text. It does not expose final-grade IDs, grading
run IDs, rubric details, hidden-test content, execution/compiler output, LLM
explanations/evidence/suggestions, reviewer rationale, release actors,
eligibility audit data, or fingerprints.

The route sets `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`.
Existing student access to aggregate objective-run summaries is unchanged;
LLM grading details and staff final-grade/release routes remain staff-scoped.
There is no frontend source directory, and no frontend was added.

## Migration and demonstration

No Phase 13C migration is required. The endpoint needs the Phase 13B
`grade_releases` table, introduced by migration `c81b27e5d904`. That migration
has not been applied by this work; `/docs` can show the route, but database
demonstration requires the schema to be upgraded separately with approval.

## Focused tests

Run from `D:\grading-system-main\backend`:

```powershell
D:\grading-system-main\.venv\Scripts\python.exe -m pytest tests\test_grade_release_service.py tests\test_student_feedback_service.py tests\test_authorization.py tests\test_objective_api.py tests\test_llm_api.py tests\test_llm_validation.py -q
```

The broader Phase 10–13B regression selection used for this phase is:

```powershell
D:\grading-system-main\.venv\Scripts\python.exe -m pytest tests\test_objective_grading.py tests\test_objective_api.py tests\test_llm_api.py tests\test_llm_validation.py tests\test_llm_integration.py tests\test_llm_worker.py tests\test_authorization.py tests\test_escalation.py tests\test_escalation_cases.py tests\test_escalation_reviews.py tests\test_evidence_integration.py tests\test_evidence_sufficiency.py tests\test_grade_aggregation.py tests\test_grade_aggregation_service.py tests\test_student_feedback_service.py tests\test_grade_release_service.py -q
```

## Phase 13D verification requirements

PostgreSQL verification must use the approved migrated schema and disposable
fixtures. In addition to the Phase 13B release/concurrency matrix in
`phase-13b-authorized-grade-release.md`, verify that concurrent student reads
observe either the pre-release 404 or the complete committed release response,
never a partial release; a failed release transaction remains unreadable; and
parallel reads do not modify submissions, final grades, or release snapshots.
SQLite tests do not establish PostgreSQL isolation or concurrency behavior.
