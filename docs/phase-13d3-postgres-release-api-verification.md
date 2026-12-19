# Phase 13D.3 authenticated PostgreSQL release API verification

The FastAPI test client uses the actual application and guarded PostgreSQL request sessions. It signs in six isolated synthetic users through `POST /auth/login`, checks their identities through `GET /auth/me`, and uses bearer tokens for the grade routes. A separate authorized session is used for the logout and revocation probe. Test dependency overrides supply the PostgreSQL session, a temporary signing key, and test grading settings. The application's authentication and authorization decisions remain in use.

## PowerShell reproduction

Check local processes and containers for grading workers. Stop before running the PostgreSQL tests if a grading worker is active. The database must already be at `c81b27e5d904`. The PostgreSQL modules verify the live target and revision before fixtures are written. They add synthetic fixtures and never consume the global queue.

```powershell
Set-Location 'D:\grading-system-main\backend'
$python = '..\.venv\Scripts\python.exe'
$env:PHASE13D_RELEASE_TEST_DATABASE_URL = (& $python -B -c "from dotenv import dotenv_values; from sqlalchemy.engine import make_url; print(make_url(dotenv_values('../.env')['DATABASE_URL']).set(database='grading_concurrency_test').render_as_string(hide_password=False))").Trim()
$env:PHASE13D_RELEASE_POSTGRES_TESTS = '1'
Remove-Item Env:EXECUTION_DOCKER_TESTS -ErrorAction SilentlyContinue
try {
    & $python -B -m pytest -q -s --tb=short tests/test_grade_release_api_postgres.py
    if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL HTTP tests failed' }
    & $python -B -m pytest -q -s --tb=short tests/test_grade_release_postgres.py
    if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL release regression failed' }
} finally {
    Remove-Item Env:PHASE13D_RELEASE_TEST_DATABASE_URL,Env:PHASE13D_RELEASE_POSTGRES_TESTS -ErrorAction SilentlyContinue
}

& $python -B -m pytest -q --tb=short tests/test_auth.py tests/test_authorization.py tests/test_grade_release_service.py tests/test_student_feedback_service.py
```

## Combined workflow demonstration

Fixture preparation creates fresh instructor and student identities, a published C++ assignment and submission, the objective and LLM rubrics, and an approved 40/60 mapping. It uses grading services and run-scoped helpers to persist labeled synthetic evidence. One of two objective tests passes, and the synthetic LLM criterion receives 8 of 10 marks. The evidence sufficiency and candidate services verify sufficient evidence and a `68.00` candidate directly. The candidate and evidence assessment have no public HTTP route.

The instructor finalizes through `POST /final-grade/` with the two selected run IDs. An owning-student GET returns 404 before release. The fixture then records a sufficient review with synthetic private rationale, and the instructor releases through HTTP. PostgreSQL readback confirms `GRADED`. The student gets the allowed payload, another student receives the same 404 body as an unreleased request, and another authorized release POST returns the original release. Objective and LLM enqueue POSTs receive 409. The test uses synthetic grading evidence and does not execute C++ or call an LLM provider.

Representative sanitized requests and responses follow. Identifiers and the release timestamp are replaced with placeholders. Paths below are relative to `/assignments/{assignment_id}/submissions/{submission_id}`.

```http
POST /final-grade/release
Authorization: Bearer <instructor token>
Content-Type: application/json

{"final_grade_id":"<final-grade-id>"}

HTTP/1.1 200 OK
Cache-Control: no-store

{"id":"<release-id>","assignment_id":"<assignment-id>","submission_id":"<submission-id>","final_grade_id":"<final-grade-id>","released_by_id":"<instructor-id>","released_at":"<timestamp>","release_policy_version":"<release-policy-version>","feedback_policy_version":"<feedback-policy-version>"}
```

```http
GET /released-grade
Authorization: Bearer <owning-student token>

HTTP/1.1 200 OK
Cache-Control: no-store
X-Content-Type-Options: nosniff

{"assignment_id":"<assignment-id>","submission_id":"<submission-id>","final_percentage":"68.00","feedback":"Final grade: 68.00%.","objective_summary":{"total_tests":2,"passed_tests":1,"failed_tests":1,"summary":"Automated tests: 1 passed, 1 failed out of 2."}}
```

```http
GET /released-grade
Authorization: Bearer <other-student token>

HTTP/1.1 404 Not Found

{"detail":"Released grade not found"}
```

## Observed results

The PostgreSQL HTTP module passed 6 tests, the PostgreSQL release regression passed 17, and the local authentication, authorization, feedback, and retrieval selection passed 156. Each final run had zero failures, skips, and deselections. The initial HTTP run had 5 passes and 1 failure because a logout probe revoked a session shared by another test. The corrected suite isolates that probe in a separate session.

Both protected database revisions and all public table counts matched before and after. At the same `c81b27e5d904` revision, disposable totals across both HTTP runs and the PostgreSQL service regression changed as follows.

| Table | Before | After |
|---|---:|---:|
| Assignments | 259 | 296 |
| Submissions | 263 | 300 |
| Objective runs | 171 | 197 |
| LLM runs | 110 | 123 |
| Final grades | 92 | 128 |
| Releases | 20 | 46 |

All eight pre-existing active objective run IDs, statuses, full-row fingerprints, submission fingerprints, and result fingerprints matched, including running job `5c7a1298-02fb-4d9d-b2f5-bc789bff9fcc`. Concurrent races and a live server or provider demonstration remain outside this checkpoint.
