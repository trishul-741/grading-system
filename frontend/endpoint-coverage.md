# Application endpoint coverage

This maps all 52 explicitly declared application operations (including health) to frontend controls. FastAPI-generated Swagger/ReDoc/OpenAPI routes are documentation, not application workflows. Paths are relative to the configured API base.

Abbreviations: `A=/assignments/{assignment_id}`, `S=A/submissions/{submission_id}`, `E=A/experiments/{experiment_id}`. Endpoint wiring does not imply live backend integration has been tested.

| API operations | UI |
| --- | --- |
| `GET /` | API connection / Check again |
| `POST /auth/register` | Create student account, followed by sign-in |
| `POST /auth/login`, `GET /auth/me`, `POST /auth/logout` | Sign-in, account, revoke-session sign-out |
| `GET /assignments/`, `POST /assignments/` | Assignment library and create draft dialog |
| `GET A`, `PUT A`, `DELETE A` | Assignment workspace, settings/publication, confirmed deletion |
| `GET A/rubrics/`, `POST A/rubrics/` | Rubric list and add criterion |
| `PUT A/rubrics/{rubric_id}`, `DELETE A/rubrics/{rubric_id}` | Edit criterion and confirmed deletion |
| `GET A/tests/`, `POST A/tests/` | Test library/public examples and create test |
| `GET A/tests/{test_case_id}`, `PUT A/tests/{test_case_id}`, `DELETE A/tests/{test_case_id}` | Inspect, edit, delete test |
| `POST A/tests/{test_case_id}/validate`, `/approve`, `/reject` | Explicit test review actions |
| `GET A/reference-solution/`, `POST A/reference-solution/`, `PUT A/reference-solution/`, `DELETE A/reference-solution/` | Staff reference editor and viewer |
| `GET A/tas`, `PUT A/tas/{ta_id}`, `DELETE A/tas/{ta_id}` | Team list, grant-by-UUID, confirmed revocation |
| `GET A/submissions/`, `POST A/submissions/`, `GET S` | Submission inbox, student editor submit, source review |
| `POST S/grade/objective`, `GET S/grading-runs/latest`, `GET S/grading-runs/{run_id}` | Objective queue, latest and explicit run lookup/polling |
| `POST S/grade/llm`, `GET S/llm-grading-runs/latest`, `GET S/llm-grading-runs/{run_id}` | LLM queue, latest and explicit run lookup/polling |
| `POST A/experiments`, `GET E`, `POST E/start`, `POST E/cancel`, `GET E/results` | Configure experiment, open by UUID/session shortcut, confirm start/cancel, results |
| `GET E/analysis`, `GET E/report` | Reliability charts/tables/details and authenticated report download |
| `GET E/submissions/{submission_id}/annotation-context` | Independent human-review code and frozen rubric |
| `POST E/submissions/{submission_id}/human-evaluations`, `GET E/submissions/{submission_id}/human-evaluations` | Record evaluation/correction/adjudication; explicitly reveal history |
| `GET A/adversarial-examples` | Example library |
| `GET E/adversarial-cases`, `POST E/adversarial-cases`, `POST E/adversarial-cases/{case_id}/review` | Pair summaries, register pair, immutable equivalence review |

## Important behavior

- Assignment managers are the owning instructor or an admin. Assigned TAs can read and grade but not edit configuration.
- Students see published/closed assignments, approved public tests, their own submissions, and objective summaries. They cannot enqueue grading or inspect LLM runs.
- Publication is validated by the backend; test validation is a status transition, not reference execution.
- All mutations use the authenticated actor. No request supplies owner/student/evaluator identities.
- Requests handle 204, string and field-list errors, 401 expiry, 403/404 scope errors, 409 conflicts, 422 validation, 503 unavailability, and unreachable API errors.
- Experiment and grading lookup forms cover history by known ID. No unsupported list-history endpoint is fabricated.
- Starting experiments explicitly warns about planned provider calls. Demo mutations fail locally and never make backend requests.
