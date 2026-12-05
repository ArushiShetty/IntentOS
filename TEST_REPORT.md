# IntentOS Checkpoint 13 test report

Validated on December 5, 2026 from `release/snh26-candidate`, based on Checkpoint 12. The release keeps the existing frontend, planner, approvals and workflow execution model.

## Results

| Suite | Collected | Passed | Failed | Skipped | Environment |
| --- | ---: | ---: | ---: | ---: | --- |
| Backend core planner and language tests | 56 | 56 | 0 | 0 | Python 3.11.9, SQLite and controlled Gemini responses or failures |
| Backend API, repository and extension tests | 69 | 69 | 0 | 0 | Seeded SQLite, FastAPI TestClient, and mocked PostgREST contracts |
| PostgreSQL audit migration assertions | 9 | 9 | 0 | 0 | Disposable PostgreSQL 16.16 with Supabase-role fixtures |
| Browser suites | 2 | 2 | 0 | 0 | Playwright Chromium, actual local UI and API with seeded SQLite |
| Live read-only checks | 14 | 13 | 0 | 1 | Configured Supabase and Gemini, including real requests outside the deterministic parser |
| Live isolated write and isolation checks | 9 | 9 | 0 | 0 | Temporary Supabase workspaces, records and accounts, removed after the run |

Pytest completed in 25.44 seconds under branch coverage. Coverage.py reported 76% combined coverage across `app`, with 97% for the planner, 91% for the executor and 27% for the Supabase repository. The standalone live and browser runs are outside that coverage figure. TypeScript and the Vite production build passed. Vite took 17.07 seconds and reported a 936.87 kB minified Three.js chunk. The backend printed a Starlette TestClient deprecation warning.

Chromium passed the six workspace routes, payment and ticket destination focus, selection and comparison with keyboard controls, verified writes and role denial, responsive behavior from 320 through 1440 pixels, reduced motion and checks for unexpected console errors. It also passed clearing and restoring objective context, state reuse with redundant navigation skipped, suggestion staging, exact approval, report loading and validation, an empty report, and CSV row totals matching the displayed report.

Live role sign-in and cross-workspace denial passed for admin, operator, viewer and an independently seeded workspace. The temporary workspace tests verified persisted ticket creation and resolution, an unchanged ticket after cancellation, duplicate rejection, actor attribution, and API audit visibility. The live read-only checks verified two `filter_payments` paraphrases through Gemini and graceful fallback with a nonexistent model. An earlier Gemini response misclassified a read request as ticket triage. The release now requires server-recognized explicit write language. Tests cover both inconsistent and write-classified model responses.

## Search, audit and deployment

Live PostgREST returned both older matches in Support and Activity after more than 200 newer records were seeded in a disposable workspace. Both endpoints returned one record per page, and Activity retained an exact count. The same checks covered a ticket summary match and a linked payment merchant match. Search strings are bounded and escaped as literals. The Activity actor-name and email lookup still depends on the bounded Auth directory, currently the first 200 Auth users. A hosted plan request was unavailable with HTTP 406. Existing scoped indexes and the local PostgreSQL schema were reviewed. Hosted PostgreSQL index selection and production latency remain unverified.

The pre-migration hosted project still exposes another actor's audit rows to a same-workspace viewer through direct PostgREST. Migration 006 closes that path, reserves direct ticket and audit mutations for the API service role, and applies the same visibility to run events. PostgreSQL checks passed for service-role writes, admin/operator/viewer/isolated visibility, anonymous reads and direct-client mutation privileges. **Apply migration 006 and confirm `HOSTED AUDIT RLS SCOPED` before deploying.** The hosted migration was not applied during this checkpoint.

Render's root, locked build, start command, production settings and `/health` were checked. Production readiness now returns HTTP 503 for missing auth, database or explicit frontend-origin configuration. CORS tests allow the configured local origin and deny an unlisted origin. Vercel's SPA fallback and build output remain configured. Git-triggered Vercel deployment is disabled for the two release refs, and the release commit uses Render's `[skip render]` directive. Hosting dashboards and deployed endpoint behavior are outside this checkpoint.

Backend `pip check` passed and all 41 installed versions matched `requirements.lock`. The frontend manifest matched `package-lock.json`, and `npm audit --omit=dev` returned zero advisories. The repository scan found no private credential matches in the reviewed files. The frontend example contains a Supabase publishable credential. The manual acceptance checklist remains unmarked.

## Scalability

The 1,000, 10,000 and 100,000 synthetic transaction runs each used three warmups and twenty measured samples per operation. All 420 measured samples met their assertions. The 100K run had a 105.83 ms median and 155.06 ms p95 for the filtered second page, and a 139.67 ms median and 295.40 ms p95 for reports. Peak process resident memory across all three datasets was 194.5 MiB. Duplicate protection required exactly one successful write and nine conflicts per sample. [Complete SQLite results and methodology](docs/SCALE_BENCHMARK_RESULTS.md) · [Raw CSV](docs/SCALE_BENCHMARK_RESULTS.csv)

The separate CPU benchmark used five warmups and forty samples per case. At 4,028 registered actions, median and p95 were 1.7290 and 3.0336 ms for irrelevant actions, and 4.5288 and 7.4842 ms for relevant actions with unavailable prerequisites. Both preserved eight explored states and the same plan cost of five. The 100K dataset remained local.

## Reproduction

From the repository root with the backend virtual environment activated and `frontend/node_modules` installed from the lockfile:

```powershell
Push-Location backend
python -m pytest --collect-only -q
python -m pytest -q
# Optional, with coverage.py installed in the active test environment
python -m coverage run --branch --source=app -m pytest -q
python -m coverage report
python -m scripts.benchmark_scale
python -m scripts.benchmark_registry_growth
Pop-Location

Push-Location frontend
node node_modules/typescript/bin/tsc --noEmit
npm.cmd run build
npm.cmd audit --omit=dev
Pop-Location

python -m playwright install chromium
python backend/scripts/playwright_release.py --screenshots ../intentos-release-screenshots
python backend/scripts/playwright_checkpoint_12.py --screenshots ../intentos-context-screenshots
```

The SQL fixture creates database roles and rolls back its test records. Use a fresh container each time:

```powershell
$fixture = 'intentos-cp13-pg-' + [guid]::NewGuid().ToString('N').Substring(0,8)
docker run -d --rm --name $fixture --network none -e POSTGRES_HOST_AUTH_METHOD=trust postgres:16-alpine
try {
    for ($attempt = 0; $attempt -lt 20; $attempt++) {
        docker exec $fixture pg_isready -h 127.0.0.1 -U postgres
        if ($LASTEXITCODE -eq 0) { break }
        Start-Sleep -Milliseconds 500
    }
    docker cp supabase ${fixture}:/cp13
    docker exec $fixture psql -U postgres -f /cp13/tests/006_api_owned_audit.sql
} finally {
    docker stop $fixture
}
```

Run the live commands only with credentials for the authorized synthetic project:

```powershell
Set-Location backend
python -m scripts.smoke_live_readonly --env-file 'C:/path/to/authorized.env'
python -m scripts.smoke_live_isolated --env-file 'C:/path/to/authorized.env' --allow-isolated-writes
```


## Checkpoint 17 production acceptance

| Check | Result |
| --- | --- |
| Vercel | Production deployment `dpl_2qWqP5XUcw8btUEm9tGigGhK8Pyq` served frontend source `a4d952ee01ae3cbaebb1da12236aa1cce3d1274e`. Its public index matched the validated artifact. The preceding deployment was `dpl_AboS8Nhj1XgpfPWCQLSwv4X19yzv`. |
| Render | Deployment `dep-dca76ch7lnhs73aihnfg` remained live at backend source `4ea163112657b05026cdffecf38acd73c7dab657`. Health confirmed production Supabase authentication. CORS allowed the Vercel origin and denied an unrelated origin. |
| Authentication and browser | Public landing, protected deep links, sign-in, session restoration, desktop and mobile views, and browser error checks passed. The owner separately confirmed the designated operator signed in through an incognito window. |
| Interaction and planning | A deployed payment investigation opened and highlighted its exact destination. Typing a follow-up kept composer focus without another scroll or route change. The contextual objective opened the linked ticket. With the identical payment objective, hosted planning returned 5 steps and cost 5 from Overview and 0 additional steps and cost 0 with the detail open. |
| Business workflows | Three-product comparison, prior-month report and CSV contents, operator approval preview and cancellation, authorized persistence, duplicate-write rejection, and viewer denial passed. Disposable workspaces and accounts were removed after checking scoped audit persistence and direct Supabase row-level isolation. |
| Local regression | TypeScript, Vite build and both affected Playwright suites passed. Browser coverage included touch and reduced motion at 320, 390 and 768px. Backend runtime code stayed fixed and the existing backend coverage and scale benchmarks were carried forward. |

Read-only checks also confirmed that the shared evaluator workspace has the linked ticket for PAY-SYN-1001, at least three eligible laptops, and prior-month report rows. Eligibility for the rolling seven-day approval example changes with time.

Render?s hosted Gemini location restriction remains documented. Two broad paraphrases safely returned unsupported through fallback. The exact failed-payments objective succeeded through the deterministic parser. No hosted Gemini success is asserted.
