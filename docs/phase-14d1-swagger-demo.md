# Phase 14C live result and Phase 14D.1 Swagger demonstration

## Live Gemini verification

The Gemini compatibility endpoint first rejected the full grading schema because its structured-output state space was too large. The adapter now inlines references and removes wire-only validation bounds and metadata for that endpoint. Diagnostic HTTP 400 responses then identified the unsupported `store` field. The adapter now omits it for Gemini and still requests strict structured JSON. Other OpenAI-compatible endpoints retain the original schema and `store=false`. Omission does not guarantee zero data retention. Local grading validation, evidence checking, and persistence rules were preserved. The focused provider, validation, worker, and API regression run passed **172 tests**.

Read-only PostgreSQL verification confirmed `grading_e2e_test` at `c81b27e5d904` and the following live result.

| Field | Result |
|---|---|
| Run | `ab970573-f8d9-4637-ad6b-d57471b96c5b` |
| Status and model | `COMPLETED`, `gemini-3.5-flash-lite` via `openai_compatible` |
| Score and percentage | `5.00 / 5.00`, `100.0000` |
| Attempts, request time, tokens | `1`, `1264 ms`, `857` |
| Evidence and persistence | One persisted criterion result. The live smoke report validated direct source evidence and PostgreSQL shows sufficient evidence. |

Previous runs `7834fc64-e5d8-40df-ba15-a06d7c13673e` and `24f45d87-0288-4768-b4c1-3d216d1c8713` remain failed, with no score or result rows. No active objective or LLM work or running experiment was found during preparation. This walkthrough uses a new assignment and new submissions only. An objective-only demo covers the full release path with real Docker. A combined demo would require a new LLM run and its evidence, so it is outside this no-additional-Gemini demonstration.

## 1. Configure two local PowerShell terminals

Run this block in each terminal before using the app or worker. It sets only process environment variables and verifies the actual database with a read-only connection. The credential-bearing URL is captured without printing it.

```powershell
Set-Location 'D:\grading-system-main\backend'
$python = 'D:\grading-system-main\.venv\Scripts\python.exe'
$target = @'
from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
try:
    url = make_url(dotenv_values("../.env")["DATABASE_URL"]).set(database="grading_e2e_test")
    engine = create_engine(url, connect_args={"connect_timeout": 5, "options": "-c default_transaction_read_only=on -c statement_timeout=5000"})
    with engine.connect() as db:
        if db.execute(text("SELECT current_database(), version_num FROM alembic_version")).all() != [("grading_e2e_test", "c81b27e5d904")]:
            raise ValueError()
    print(url.render_as_string(hide_password=False))
except Exception:
    raise SystemExit("Disposable database guard failed")
'@ | & $python -B -
if ($LASTEXITCODE -ne 0 -or -not $target) { throw 'Stop. Disposable database preflight failed.' }
$env:DATABASE_URL = $target.Trim()
Remove-Variable target
$env:OBJECTIVE_GRADING_API_ENABLED = 'true'
$env:OBJECTIVE_GRADING_ENVIRONMENT = 'development'
```

## 2. Provision accounts and start the API when ready

In the first terminal, run these commands once. The existing account CLI prompts for each password without echoing it. If a demo account already exists, stop and verify the identity before reusing it.

```powershell
& $python -B -m app.auth.manage create-user --email phase14d-instructor@example.test --name 'Demo Instructor' --role INSTRUCTOR
if ($LASTEXITCODE -ne 0) { throw 'Instructor provisioning failed.' }
& $python -B -m app.auth.manage create-user --email phase14d-student@example.test --name 'Demo Student' --role STUDENT
if ($LASTEXITCODE -ne 0) { throw 'Student provisioning failed.' }
& $python -B -m app.auth.manage create-user --email phase14d-other@example.test --name 'Demo Other Student' --role STUDENT
if ($LASTEXITCODE -ne 0) { throw 'Second student provisioning failed.' }
& $python -B -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open [Swagger UI](http://127.0.0.1:8000/docs). For each sign-in, use **Try it out** on `POST /auth/login`, copy `access_token`, and paste the token alone into **Authorize**. When switching roles, clear the previous authorization first. The Swagger authorization dialog's **Logout** clears the browser token. Use the API's `POST /auth/logout` if you also want to revoke the session.

## 3. Instructor creates and publishes the assignment

| Method and path | JSON request body |
|---|---|
| `POST /auth/login` | `{"email":"phase14d-instructor@example.test","password":"<password you entered>"}` |
| `POST /assignments/` | `{"title":"Phase 14D C++ Addition Demo","description":"Read two integers from stdin and print their sum.","language":"CPP","input_format":"Two space-separated integers","output_format":"One integer followed by a newline"}` |
| `POST /assignments/{assignment_id}/rubrics/` | `{"criterion":"Addition correctness","description":"Print the expected sum on the approved test.","max_marks":10,"weight":100,"evaluation_type":"TEST"}` |
| `POST /assignments/{assignment_id}/tests/` | `{"input":"2 3\n","expected_output":"5\n","visibility":"HIDDEN","source":"INSTRUCTOR","category":"NORMAL"}` |
| `POST /assignments/{assignment_id}/tests/{test_case_id}/validate` | No body |
| `POST /assignments/{assignment_id}/tests/{test_case_id}/approve` | No body |
| `PUT /assignments/{assignment_id}` | `{"status":"PUBLISHED"}` |

Save the returned assignment `id`, rubric `id`, and test-case `id`. Enter those in the corresponding Swagger path fields. Keep the rubric and test configuration fixed from mapping approval through finalization.

## 4. Student submits, instructor approves mapping and grades

Sign in again with `{"email":"phase14d-student@example.test","password":"<password you entered>"}`. Use the new token for `POST /assignments/{assignment_id}/submissions/` and save the resulting submission `id`.

```json
{"language":"CPP","source_code":"#include <iostream>\nint main() { int a, b; if (!(std::cin >> a >> b)) return 1; std::cout << (a + b) << '\\n'; }\n"}
```

Switch back to the instructor. Use `POST /assignments/{assignment_id}/grade-aggregation-approvals/`. Replace the two bracketed values with the saved UUIDs.

```json
{
  "mappings": [{
    "criterion_id": "<rubric UUID>",
    "source": "OBJECTIVE",
    "objective_test_ids": ["<test case UUID>"],
    "semantic_scope_ids": ["addition-correctness"],
    "semantic_scope_statement": "Grades only the expected sum from the approved addition test."
  }],
  "semantic_non_overlap_confirmed": true
}
```

Use `POST /assignments/{assignment_id}/submissions/{submission_id}/grade/objective` with `{}`. The response should be `202`; save its run `id`. In the second guarded terminal, run the real Docker worker for that UUID only.

```powershell
$runId = Read-Host 'Paste the objective run UUID returned by Swagger'
$runId = ([guid]$runId).ToString()
& $python -B -m app.grading.worker --run-id $runId
```

Verify `GET /assignments/{assignment_id}/submissions/{submission_id}/grading-runs/{run_id}` as instructor. Expect `COMPLETED`, 1 passed, 0 failed, and 100%. If the result is incomplete or failed, stop before finalization.

## 5. Finalize, release, and verify privacy

The finalization endpoint calculates and persists the grade from the selected completed run. There is no separate public grade candidate endpoint.

| Actor | Method and path | JSON body or expected result |
|---|---|---|
| Instructor | `POST /assignments/{assignment_id}/submissions/{submission_id}/final-grade/` | `{"objective_run_id":"<objective run UUID>"}`. Save the returned final-grade `id`. Expect `"final_percentage":"100.00"`. |
| Owning student | `GET /assignments/{assignment_id}/submissions/{submission_id}/released-grade` | `404 {"detail":"Released grade not found"}`. |
| Instructor | `POST /assignments/{assignment_id}/submissions/{submission_id}/final-grade/release` | `{"final_grade_id":"<final-grade UUID>"}`. Expect `200`. |
| Owning student | `GET /assignments/{assignment_id}/submissions/{submission_id}/released-grade` | `200`, percentage `"100.00"`, feedback `"Final grade: 100.00%."`, and aggregate counts of 1 passed, 0 failed. |
| Second student | Same GET and IDs after signing in as `phase14d-other@example.test` | `404 {"detail":"Released grade not found"}`. |

Optional instructor check: repeat the release POST and compare the returned release ID. The ID should match the original. The owning student can verify `GRADED` through the submission GET.

Stop the foreground server with Ctrl+C after the demo. Close the demo terminals to discard their database and objective API overrides. No account, server, worker, or demonstration operation was executed during preparation.
