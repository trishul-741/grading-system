# GradeLab frontend

A React + TypeScript application for the existing FastAPI backend. Includes role-aware assignment management, a Monaco coding workspace, objective and LLM grading, reliability experiments, blind human annotation, adjudication, and adversarial review.

## Local development

Requires Node.js 22 and npm. From this directory:

```powershell
npm ci
npm run dev
```

Open http://127.0.0.1:5173. The login screen also offers a clearly marked, read-only instructor/student preview with synthetic data. No backend or provider calls occur in preview mode. Preview mode cannot save anything.

The dev server proxies `/api` to `http://127.0.0.1:8000`. Copy [.env.example](.env.example) to `.env.local` to change `API_PROXY_TARGET`, or set `VITE_API_BASE_URL` for a separately configured API. Only public configuration belongs in Vite variables. Never put provider credentials or signing secrets in the frontend.

Run the backend and its migrations using the existing [authentication](../docs/authentication.md), [objective grading](../docs/objective-grader.md), [LLM grading](../docs/llm-grader.md), and [reliability](../docs/reliability-framework.md) guides. Students can register through the sign-in screen; staff accounts are provisioned through the backend CLI. Grading workers run separately. This frontend does not enable development-gated APIs, migrate databases, or call models directly.

## Validation

```powershell
npm run build
npm test
npx playwright test
```

Browser tests expect the dev server at port 5173 and Microsoft Edge installed. Change `channel` in [playwright.config.ts](playwright.config.ts) for another installed Playwright-compatible browser. The suite covers preview navigation, role visibility, API request contracts, responsive layout, and error handling; it does not replace live PostgreSQL/Docker/provider integration tests.

## Production hosting

`npm run build` produces `dist/`. Serve these static files with an SPA fallback and a same-origin `/api/` reverse proxy to FastAPI. The development proxy is not included in the build. See [nginx.conf.example](nginx.conf.example). For a separate API origin, configure an explicit backend CORS allowlist. Serve over HTTPS. Browser routing paths use `/assignments`, `/submission`, and `/experiment`; API traffic is prefixed `/api` to avoid clashes.

## Sessions, data, and permissions

- Access tokens live in memory only. Refreshing the page requires signing in again. Tokens expire using `expires_in`; HTTP 401 clears the session, API cache, and code drafts. Logout calls the revocation endpoint before clearing the local session.
- Query cache and code drafts are scoped to the in-memory session. Source code is never written to browser storage. Drafts survive navigation inside a session, but not refresh or logout.
- Only theme preference and session-scoped experiment shortcuts are stored locally. Experiment shortcuts are user/assignment scoped and are not a complete server index.
- Staff permissions are reflected in navigation, but the backend remains authoritative. TA configuration editing and student access to staff grading are hidden.
- Human annotation starts with the blind context endpoint. Prior human annotations are fetched only when the reviewer explicitly reveals history. Corrections explicitly supersede the latest annotation; adjudication requires instructor/admin permission and compatible annotation IDs.
- API responses are rendered as text/React elements. Authenticated HTML reports are downloaded, never injected into the app.
- Motion honors `prefers-reduced-motion`; theme, forms, native dialogs, focus outlines, and layouts support keyboard and small-screen use.

## Interactive assessment visuals

- Assignment cards offer keyboard-accessible quick views. Dashboard submission activity uses the selected assignment's existing, permission-checked submissions endpoint; live sessions poll every three seconds while this view is mounted. Preview activity remains synthetic and labelled.
- Grading timelines reflect `QUEUED`, `RUNNING`, and terminal statuses. Compilation and individual test phases are not separately reported by the current API, so the interface does not invent detailed progress or percentages.
- LLM rubric evidence with valid line ranges links to highlighted source in Monaco. Criterion score bars retain missing marks as unavailable.
- Reliability charts switch between model/human comparisons and individual completed repeated scores. Expand the chart data table for full submission identifiers and exact values; missing scores are excluded rather than converted to zero.
- Loading skeletons, confirmation icons, quick-view dialogs, and the decorative login illustration provide visual feedback. Motion respects the operating system's reduced-motion preference; the login code animation is explicitly illustrative.

## API boundaries

See [endpoint-coverage.md](endpoint-coverage.md) for every application route. No user directory, experiment listing, automatic submission grading, student run-code endpoint, refresh-token endpoint, or final-grade publishing is assumed. Objective execution is C++ only. Latest grading means latest attempt, not latest successful score. Null/incomplete scores are not displayed as zero. Metadata and full statistical results remain available in expandable detail sections.

API-facing DTOs are maintained in [src/types.ts](src/types.ts). They have not yet been generated from a running OpenAPI schema; keep them synchronized when backend contracts change.

### User administration

Administrators can open **People & access** in the sidebar to search by name/email, filter by role, page through accounts, create accounts, reset another user's password, and enable/disable non-admin accounts. The first administrator must still be provisioned with the existing operator CLI. Public registration remains student-only; preview mode does not provide administrator access.

The `/admin/users` API checks the persisted active ADMIN identity on every request. Password reset and disabling revoke all target sessions. Passwords are hashed and never returned; directory responses exclude credential fields. Administrator deactivation and self-password reset remain operator CLI tasks to prevent UI lockout. Password delivery is manual through an approved secure channel; no email reset or forced first-login password-change workflow is implemented.

API additions: `GET /admin/users` (q, role, offset, limit), `POST /admin/users`, `POST /admin/users/{id}/password`, `PATCH /admin/users/{id}/status`. No database migration is required.
