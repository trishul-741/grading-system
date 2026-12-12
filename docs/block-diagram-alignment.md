# Block diagram alignment and remaining elements

This assessment maps the supplied GradeLab diagram to repository evidence. Code
presence, local runtime verification, and production readiness are different claims.

## Diagram-to-code mapping

| Diagram block | Implementation | Status and practical limit |
| --- | --- | --- |
| Student, Professor, Administrator | JWT sessions, assignment ownership, TA memberships and admin user management | Implemented. Professor maps to INSTRUCTOR; TA is an additional supported role. |
| Web application / client | React workspace, submission editor, rubric evidence, experiments, reviews, final-grade controls | Implemented. Student access remains restricted. |
| FastAPI, authentication, validation | [Application](../backend/app/main.py), authentication dependencies and Pydantic request schemas | Implemented; deployment needs HTTPS and managed secrets. |
| Assignment management | Assignment, rubric, approved test and reference-solution services | Implemented. |
| Submission management | Immutable submitted code with student ownership and staff review | Implemented. |
| Experiment management | Frozen experiment configuration, repeated runs, human annotations and adversarial variants | Implemented; no general experiment-directory endpoint. |
| Grading Orchestrator | [Workflow API](../backend/app/routers/grading_workflow.py) and [workflow panel](../frontend/src/GradingWorkflow.tsx) | Added shared preflight, latest-run summaries and explicit dispatch to one engine at a time. No atomic combined dispatch, automatic grading on upload, or automatic publication. |
| LLM-based rubric grading / LLM provider | Independent worker, prompt, structured-output adapter, evidence validator, persisted criteria | Implemented. Gemini was verified on a synthetic readability submission; this is not a model-quality benchmark. |
| Objective grading / isolated Docker execution | Objective queue and worker plus bounded Docker C++ execution | Implemented for C++ only. API is development-gated; current enablement and worker availability must be checked separately. |
| Repeated grading runs | Experiment scheduler advanced by the LLM worker | Implemented for LLM experiments. Do not describe it as a general repeated objective-execution scheduler. |
| PostgreSQL database | Run records, source hashes, configurations, criteria, decisions and releases | Implemented. Database availability alone does not prove worker readiness. |
| Audit logs and provenance | Run metadata, immutable grading evidence and append-only human-review audit events | Partial: this is not a comprehensive security audit trail for every login and CRUD action. |
| Frozen experiment snapshots | Experiment snapshots and per-run source/configuration hashes | Implemented. Historical records must not be relabelled after changing models. |
| Score comparison | Model repetitions, independent human annotations and analysis | Implemented; valid comparison requires paired observations. |
| Agreement and reliability metrics | MAE/RMSE/bias, agreement and repeatability calculations, uncertainty and small-sample guards | Implemented. Missing measurements remain unavailable, not zero. |
| Research reports and exports | Analysis API, HTML report and frontend download | Implemented. No claim of a general PDF or CSV export service. |

## Added development connection

The submission review now has a **Grading workflow** panel above the individual
result tabs. It reads `GET /assignments/{assignment_id}/submissions/{submission_id}/grading-workflow`
and dispatches `POST .../grading-workflow/dispatch` with `{"engine":"LLM"}` or
`{"engine":"OBJECTIVE"}`. The existing single-engine APIs remain compatible.

The panel shows required engines from TEST/LLM rubric criteria, static configuration
availability, known blockers, latest run identifiers and status, and navigation to
selected run evidence, human reviews, and repeated-run analysis. HYBRID criteria
are blocked rather than assigned an invented weighting policy. Configuration is
not a live readiness test: worker status is explicitly UNKNOWN. Existing service
locks and uniqueness rules remain authoritative if state changes after preflight.

## Add these missing blocks and arrows to the diagram

1. **Background worker processes** between durable PostgreSQL queues and each
   grading engine. The API queues work; HTTP handlers do not synchronously execute
   student code or call the model. Experiment scheduling is advanced by the LLM worker.
2. **Human rubric annotations / adjudication** feeding score comparison. Human
   reference scores are needed to claim agreement with human evaluators.
3. **Evidence sufficiency → escalation case → human review**, separate from a
   numeric confidence score. Evidence availability is not calibrated confidence.
4. **Aggregation mapping approval → finalization → explicit grade release →
   student feedback**. Keep this path separate from research analytics and model output.
5. **Role-filtered API responses** on the return arrow to the presentation layer.
   Hidden tests and staff LLM evidence must not flow directly to student clients.
6. **External provider boundary** around Gemini: the LLM worker sends rubric/source
   input over HTTPS; the API credential remains server-side. Docker execution is
   a separate local isolation boundary.

The supplied image cuts off connections at its lower edge. Include explicit
return arrows from analysis/reporting and released feedback to the client, through
the API/access layer. Actors should reach application services through that layer,
not by direct database access.

## Remaining development work (not implemented by this change)

| Priority | Missing or partial capability | Completion evidence required |
| --- | --- | --- |
| High | Continuous worker operation and process supervision | Deployment-managed API, objective worker, LLM worker, graceful shutdown and restart tests. A one-run verification is insufficient. |
| High | Readiness/heartbeat monitoring | Authenticated status for database, sandbox image/cgroup support, worker heartbeat and provider availability, without leaking credentials. |
| High | Production objective execution gate | Explicit supported deployment policy and sandbox validation; do not bypass the development-only restriction for deployment. |
| High | Full security audit trail | Defined audited events, actor attribution, bounded retention, access controls and tamper-resistance tests. |
| High | Quality and robustness evaluation | Representative submissions with human labels, repeated Gemini runs, adversarial cases and measured agreement/dispersion. |
| Medium | Experiment and grading history directories | Authorized paginated APIs and matching UI filters. Latest/known-ID lookup is not a complete history browser. |
| Medium | Reviewer/TA directory | Scoped eligible-user search; current UUID entry remains necessary. |
| Medium | Additional execution languages | Isolated per-language images, resource limits and adversarial execution tests. |
| Medium | Company-server operations | HTTPS, backups with restore tests, retention policy, monitoring, provider budget/quota alerts and documented ownership. |

No student grade was automatically finalized or released as part of this alignment.
