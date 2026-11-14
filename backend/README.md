# Backend

The API is a FastAPI application under `src/hr_platform`. Database connections are created from `DATABASE_URL`; credentials are supplied by the local Compose configuration, never stored in source files. Alembic migration `0002_hr_access_and_surveys` adds HR users, revocable sessions and draft surveys; `0003_public_collection` adds publication snapshots and synthetic responses; `0004_reports_and_demo` adds action plans, comment categories and a persistent database-mode marker. `0005_product_foundation` adds shared HR access, explicit administrators, draft revisions, cases and invitation/response constraints. `0006_template_origin` adds nullable template identity/version without changing existing questions or answers. `0007_personal_collection` retains old common collections and adds collection mode, immutable notices and invitation link revisions. `0008_analysis_versions` adds immutable manual analysis snapshots with author/revision; old answers/actions/categories are unchanged. `0009_standalone_actions` migrates local JSON plan items to global action identities with revisioned events and preserved archives. `0010_ai_jobs` adds immutable AI input snapshots, persisted jobs/leases and a durable pacing/quota gate. `0011_survey_series` adds immutable series cores, membership, parent-survey provenance and idempotent repeat commands. `0012_demo_showcase` adds fictional dataset provenance; installation is an explicit, demo-only atomic CLI operation. Readiness requires the current migration revision. Run all migrations before starting the API.

## Local checks

Stage 7 includes a database-free qualification CLI and synthetic-demo job API/worker. Live enabling requires a current successful qualification receipt; tests inject a provider only inside owned disposable instances. See [qualification status](../docs/development/stage-7-verification.md), [job contract](../docs/architecture/stage-7-jobs-contract.md) and [operations](../docs/development/ai-operations.md). Keys belong only in server environment / ignored `.env.ai.local`, never the frontend. NEXT-023 and live acceptance remain open.

Install the locked runtime and development dependencies from the repository root:

```powershell
uv sync --project backend --locked
& .\backend\.venv\Scripts\python.exe -m pytest -c backend\pyproject.toml backend\tests
```

## Run on the host (PowerShell)

Run all commands below from the repository root after installing dependencies. Start a disposable local PostgreSQL instance first; for the example database use `docker compose --env-file .env.example up -d db`.

Set the environment explicitly. The application does not load `.env.example` automatically; the legacy prototype's `.env` has been removed from the working tree. The values below match the local defaults in [.env.example](../.env.example); adjust the database URL and browser origin if you change them. `PYTHONPATH` must point to `backend/src`, because the project is not installed as a Python package.

```powershell
$env:APP_ENV = 'development'
$env:APP_DATA_MODE = 'standard'
$env:SURVEY_COLLECTION_MODE = 'synthetic'
$env:DATABASE_URL = 'postgresql+psycopg://hr_platform:local-development-only@localhost:5432/hr_platform'
$env:WEB_ORIGIN = 'http://localhost:5173'
$env:SESSION_SECRET = 'development-only-session-secret-change-for-production'
$env:PYTHONPATH = (Resolve-Path .\backend\src).Path

& .\backend\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
```

After the migration succeeds, create an HR account in the same terminal:

```powershell
& .\backend\.venv\Scripts\python.exe -m hr_platform.auth.cli create-hr --admin --email hr@example.com
```

The command prompts for a password twice rather than accepting it as an argument; use at least 12 characters. Then start the API:

```powershell
& .\backend\.venv\Scripts\python.exe -m uvicorn hr_platform.main:app --reload --no-access-log
```

In another terminal, run `npm --prefix web ci` and `npm --prefix web run dev` from the repository root. Open `http://localhost:5173`; Vite proxies `/api` to the backend. For the full Compose workflow, including account creation inside the API container, see the [root README](../README.md#локальный-запуск).

## Product foundation (stage 1)

See the [contract](../docs/architecture/stage-1-contract.md) and [verification record](../docs/development/stage-1-verification.md). All authenticated active HR share company surveys, reports, actions and cases. `created_by_id` remains authorship metadata. Historical retention/department-process surveys remain readable with their original semantics; their drafts cannot be edited or published. New surveys accept onboarding/pulse/exit; new onboarding/exit use personal invitations; pulse supports all four types through a common link.

`PATCH /api/surveys/{id}` requires `expected_revision` (initially 1); a successful update increments `revision`, a stale update returns 409 without overwriting saved data. Stage 3 implements autosave and comparison in the UI. POST publication requires JSON `{ "expected_revision": N }`; DELETE requires `?expected_revision=N`. Both reject stale versions with 409. Publication and closure increment the survey revision.

Only explicitly assigned admins can GET/POST `/api/admin/hr-users` and PATCH `/{id}` (`is_active`, `is_admin`). Deactivation revokes all sessions; reactivation does not restore them. The last active admin is retained. Existing accounts remain non-admin after migration. Bootstrap an existing active account with `python -m hr_platform.auth.cli grant-admin --email hr@example.com`; the CLI is an operator command, not a public registration endpoint. Account removal is not exposed, and the author FK is RESTRICT. No editable company-settings endpoint is currently exposed.

Cases use GET/POST `/api/cases`, GET/PATCH `/{id}` and idempotent PUT `/{id}/surveys/{survey_id}` to attach a case to a matching personal draft or open survey. Create requires case_type, fictional person_name, event_date and `synthetic_acknowledged: true`; optional department/context/responsible_hr_id are documented in OpenAPI. PATCH requires acknowledgement plus expected_revision. Writes require synthetic collection enabled. Case reads include invitation history without tokens. Stage 4 implements issuance, rotation, revocation and personal submissions as described below.

## Synthetic collection and integration checks

`SURVEY_COLLECTION_MODE` accepts only `disabled` (the default) or `synthetic`. Disabled mode blocks publication and public reads/submissions with HTTP 503; HR can still close an open survey. Synthetic mode requires explicit `synthetic_acknowledged: true` in each response. This acknowledgement is a demonstration safeguard, not automatic detection of real data; use a dedicated disposable instance and database. There is no real-data mode or approval for a pilot.

Publication freezes the question list. Published and closed surveys cannot be edited or deleted through the draft API; closing revokes collection for that link. Public reads expose title, objective, published questions and participation conditions, plus the frozen participant name for personal links; internal HR context is excluded. Submissions use the selected language and question IDs, with strict scale bounds and a 4000-character text limit; unknown question IDs and extra fields are rejected. Current shared-link responses retain a null `invitation_id`; personal responses use the unique invitation reference. They store survey ID, answers, language, generated response ID, submission time and demo metadata; no respondent account, IP or user-agent is stored by the application model. Infrastructure logs still require separate review. Shared links permit repeated submissions; there is no respondent tracking or exactly-once guarantee.

To run the HTTP integration checks, create a synthetic HR account in a disposable local instance with migrations applied and synthetic collection enabled. Set `HR_INTEGRATION_ORIGIN` to its web origin and `HR_INTEGRATION_EMAIL` / `HR_INTEGRATION_PASSWORD` to that test account in the environment. From the repository root:

```powershell
& .\backend\.venv\Scripts\python.exe backend\tests\integration_hr_flow.py
& .\backend\.venv\Scripts\python.exe backend\tests\integration_collection_flow.py
# Requires the isolated demo instance:
& .\backend\.venv\Scripts\python.exe backend\tests\integration_reporting_flow.py
```

The first check exercises draft CRUD and session revocation. The second exercises publication, validation, submission and closure through the web proxy. Its published/closed survey remains in the disposable database for inspection. The third checks legacy common pulse reporting, empty/small reports, arithmetic, action-plan revisions and manual categorization. Stage 4 personal collection is covered by the full delivery harness and browser flow. The scripts accept only localhost origins and must never run against a customer database.

## Reports and demo isolation

Closed common scale/text surveys expose `GET /api/surveys/{id}/report` and `PUT /api/surveys/{id}/actions` to every active HR in the company; writes require CSRF. Reports revalidate each answer, use per-question denominators and hide means/distributions below five valid values. This is a demonstration display threshold, not an approved pilot policy. The old plan API projects legacy items from standalone action rows. Its replacement adapter shares the survey action revision with the new per-action API and preserves advanced sources/history.

`APP_DATA_MODE=standard` uses `DATABASE_URL`; `demo` requires a distinct `DEMO_DATABASE_URL` and a matching persistent `instance_settings` marker. Startup and database sessions check the marker. CLI account creation and Alembic use the same active database selection. Initial demo provisioning rejects nonempty databases. In demo mode only, the generator and raw comments/manual categories are enabled; standard reports omit raw text and themes. The demo cookie is `hr_demo_session`, so it does not overwrite `hr_session` on the same host.

Use the standalone [demo instructions](../docs/development/demo.md) for Compose, generation and the complete workflow. Keep standard/demo secrets, credentials and volumes separate.

## Deployment boundaries

`WEB_ORIGIN` must match the browser origin. In production, `APP_ENV=production` requires an HTTPS origin and a unique `SESSION_SECRET` of at least 32 characters; HTTPS must reach the app directly or through a properly trusted TLS proxy. The development Compose configuration is not production-ready, and real responses remain prohibited until the pilot gate is approved.

The Compose API container applies migrations before starting the local development server; production deployments must use a controlled migration step and production secret management. Access logs are disabled in the provided commands to avoid recording public survey tokens.

The dated verification results and known limitations are recorded in the [handoff](../docs/planning/handoff.md#проверки-и-известные-ограничения).

For the full delivery check (including Playwright and restoring a PostgreSQL backup into a new database), see the [delivery runbook](../docs/development/delivery.md). `/api/health` is process liveness; `/api/ready` checks database availability and its persistent mode marker and returns 503 when unavailable. These plain-HTTP healthchecks belong to the local development/demo deployment; production TLS/proxy checks need the separate pilot review.

## Survey preparation (stage 3)

`GET /api/surveys/templates` now returns six versioned bilingual bases. Send `template_id` with its matching scenario in POST `/api/surveys`; the server copies the questions and retains template_id/template_version. Both fields remain null for historical surveys and clients creating without an explicit template; no retroactive template is assigned. The catalog and review limits are documented in [survey bases](../docs/product/survey-bases.md).

The four-type editor autosaves valid drafts with sequential expected revisions, keeps subsequent input during a request, pauses after network errors and compares server/local versions on conflict. It reads the server before replaying an uncertain write. Public preview shares answer fields with the employee form and sends no responses. Stage 4 enables publication of these formats with their matching collection flow. See the [contract](../docs/architecture/stage-3-contract.md) and [verification](../docs/development/stage-3-verification.md).

## Personal collection (stage 4)

See the [contract](../docs/architecture/stage-4-contract.md) and [verification](../docs/development/stage-4-verification.md). A personal survey requires at least one matching case before publication. GET `/{survey_id}/collection` exposes counts and invitation states; POST `/{survey_id}/invitations/{id}/issue` requires `expected_revision` (initially 0), optionally `expires_in_days` (1–30, default 7). Its response returns `/i/{token}` once. Only the hash is persisted. POST `/revoke` takes the current link revision. Rotation invalidates the previous URL; completed invitations cannot be reissued.

GET/POST `/api/public/invitations/{token}` (`/responses` for POST) use no employee account. The published snapshot validates scale, text and stable single/multiple choice IDs. Answer and completion commit atomically. Unknown tokens return 404, closed/expired/revoked links 410, used personal invitations 409. Survey→invitation→case is the mutation lock order.

GET `/{survey_id}/responses` and `/{survey_id}/responses/{id}` under `/api/surveys` require active HR and work immediately for personal responses. Common collections expose no individual-response API. Their repeated submissions are not a count of unique people. Stage 5 analysis supports all four types; legacy generation/plan/category compatibility remains limited to common scale/text formats. The new action API supports all directions and source kinds.

## Analysis and manual versions (stage 5)

GET `/api/surveys/{id}/analysis` works for open/closed surveys. Optional `date_from` and `date_to` are UTC submission dates, inclusive; responses after calculation time are excluded. The [method contract](../docs/architecture/stage-5-contract.md) defines question denominators, four-type validity, HALF_UP rounding and demo small groups. Personal rows require a completed matching invitation; orphan records are explicitly excluded. The common pure metrics module also serves the closed legacy report.

Individual evidence is returned only for personal collection or a verified isolated demo DB. Common standard results expose no response IDs/values. GET `/analysis/versions` returns version headers; GET `/analysis/versions/{revision}` returns the immutable summary/themes/snapshot. POST `/analysis/versions` requires CSRF, closed collection, UUID `request_id`, `expected_revision`, fingerprint of the current selected period, optional dates, summary and themes with source references. Maxima: 10000 summary characters, 20 themes, 100 distinct valid sources per theme. The server validates sources against the survey/period and calculates separate source/comment/response/case counts.

The survey row serializes competing saves. Stale revisions or fingerprints return 409; the same author/request/content returns the original record on retry, while altered reuse of an ID is rejected. Versions cannot be edited/deleted through the API. Historical categories remain untouched and may be explicitly imported. See [verification](../docs/development/stage-5-verification.md).

## Standalone actions (stage 6)

GET `/api/actions` returns a server-paginated `{items,total,offset,limit,as_of_date}` list. Filters: survey_id, case_id, response_id, analysis_version_id/theme_id, scenario, status, owner, q, deadline (overdue/today/upcoming/none), due_from/to. Limit 1–100, default 30. Overdue means planned/in_progress with due_date before one UTC reference date.

GET `/api/actions/source` validates source metadata for creation. POST `/api/actions` requires UUID request_id, survey_id/source_kind, description and optional editable fields. Source response requires a completed matching personal invitation and works before closure; theme requires a saved version ID/theme ID; survey requires closure. Common theme access retains the isolated-demo boundary. PATCH `/{id}` takes UUID request_id, expected_revision and the complete editable fields (description required); source fields are immutable. GET `/{id}/history` exposes append-only revision snapshots with authors. Writes require active HR, Origin and CSRF. There is no new delete endpoint.

Statuses planned/in_progress/completed/cancelled are independent of effect_state not_assessed/observed. Cancellation needs a reason; observed needs a written observation and does not imply improvement. Description max 1000, owner max 120, expected_result/cancellation_note max 2000, observation max 4000.

Mutation lock order is survey→action. Data/event/global legacy-plan revision commit atomically. Matching UUID retries do not duplicate records/events; changed reuse, stale revisions and removed legacy items return 409. Migration uses UUID5 of survey/local ID, preserves original legacy item JSON, and does not invent historical authors or completion times. Survey.action_plan is a preserved archive, not a writable/live plan. The old PUT is an adapter over legacy rows only; omitted old items remain cancelled/read-only in history, and new response/theme actions survive it. See the [contract](../docs/architecture/stage-6-contract.md) and [verification](../docs/development/stage-6-verification.md).

## Series and overviews

`POST /api/surveys/{id}/repeat` creates a draft from a closed published form with a caller UUID and expected revision; it never copies invitations or results. `GET /api/surveys/{id}/series` reports strict bilingual core compatibility and per-wave metrics. `GET /api/overview` and `/api/overview/{onboarding|pulse|exit}` share arithmetic with survey results and accept inclusive UTC `date_from`/`date_to`. Named accumulation selects each case’s latest response per matching series/question/context, while common collections remain separate submission counts. [Stage 8 contract](../docs/architecture/stage-8-contract.md).

Fictional company installation and the isolated launcher are documented in [stage 9](../docs/development/stage-9-verification.md). No provider calls or real employee data are used.
