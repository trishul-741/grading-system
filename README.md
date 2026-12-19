# grading-system

Reliable LLM-Based Programming Assignment Grading System.

## Windows development startup and grade approval

After installing dependencies and applying database migrations, run all services
from the repository root:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/start-dev.ps1
```

The supervisor starts the API, frontend, objective worker, LLM rubric worker,
and test-generation worker. It adopts existing processes from this checkout,
avoids duplicate supervisors, and restarts exited processes. Docker-dependent
workers wait for Docker Desktop, starting it when installed alongside the Docker
CLI. For a nonstandard installation, enable Docker Desktop's start-at-login setting.
PostgreSQL uses the persistent Compose volume and its existing restart policy.
Operational status and per-process logs are in `.runtime/` (not versioned).

To install a per-user Windows login task, so the supervisor starts again after
reboot and login:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/start-dev.ps1 -InstallStartup
```

The task is named `GradeLab-...` in Windows Task Scheduler; disable or delete that
task to remove automatic startup. No passwords or API keys are stored in it.
This is a single-machine development launcher, not a production service manager.
It does not apply migrations or change saved grades on startup.

For final approval, approve the assignment's rubric-to-evidence mapping first.
Changing that mapping, the rubric, or approved tests creates a new configuration.
On the submission's **Final grade approval and release** panel, run any outdated
evaluations using the supplied buttons. The panel refreshes automatically and
selects the current saved evidence for **Review and approve final grade**.
Approval and release remain separate instructor actions. Mapping approvals,
evaluation results, final grades and release receipts are database records;
refreshing or restarting the API does not remove them. Retrying an identical
committed approval returns the same grade instead of creating a duplicate.

Queued jobs remain queued across process restarts. A process restart during a
provider request follows the LLM worker's stale-run recovery policy. The objective
CLI holds an OS process-lifetime lock. After acquiring that lock, a restarted
worker marks interrupted RUNNING suites INCOMPLETE, preserves committed test
evidence, and makes their submissions retryable from the approval panel. It never
assigns a partial score. Use one checkout on one host for objective workers; this
local lock is not a distributed lease for multiple machines or checkouts. Stop
older objective workers before first adopting this launcher/locking version.

The hardened C++ execution worker, limits, result contract, setup commands,
verification report, and remaining deployment risks are documented in
[the execution-engine guide](docs/execution-engine.md).

Execution is available through a local worker CLI. The FastAPI app does not
expose an execution endpoint.

The [authentication and authorization guide](docs/authentication.md) describes
Argon2id accounts, expiring revocable access tokens, instructor ownership, TA
membership, and student privacy. Existing resource routes now require a user
Bearer token. It includes local account setup, the permission matrix, migration
details, audited endpoints, and verification results.

The [Objective Test Grader](docs/objective-grader.md) queues persistent grading
runs through protected development API routes. A separate worker executes only
approved test snapshots, persists per-test evidence, and computes an objective
percentage without finalizing the assignment grade. The guide includes migration,
API, worker, testing, and recovery instructions.

The [LLM Rubric Grader](docs/llm-grader.md) adds a separate asynchronous worker
for instructor-defined LLM criteria, with immutable rubric snapshots, validated
source evidence, private staff-only results, bounded provider retries, and
independent scores. The guide documents configuration, API examples, adversarial
handling, and mocked-provider versus PostgreSQL integration tests.

## LLM test generation

Assignment owners can open **Test cases → Generate test cases** after saving a
reference solution in **Reference**. The hosted model proposes inputs. A separate
worker executes the C++ reference solution to derive expected outputs and saves
hidden, validated cases for instructor review. Choosing **Approve** includes a
case in objective grading. Review input constraints before approving.

Apply migrations and start the generation worker from the backend directory.
It uses the existing `LLM_GRADING_*` provider settings and the C++ execution image.

```powershell
..\.venv\Scripts\python.exe -m alembic upgrade head
..\.venv\Scripts\python.exe -m app.test_generation.worker
```

Generation jobs persist provider attempts, usage, and scheduled retries. They
respect the shared provider cooldown and configured retry limits. Generated
cases enter the grading configuration when the instructor approves them, which
requires reviewing the grade mapping and rerunning affected evaluations.

The [Reliability Evaluation Framework](docs/reliability-framework.md) orchestrates
controlled repeated grades, stores independent human annotations and adjudications,
and reports consistency, agreement, adversarial comparisons, latency, and explicit
token costs. It reuses the LLM worker and preserves every attempt without making
confidence-based grading or final-grade decisions.
