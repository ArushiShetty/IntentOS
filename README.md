# IntentOS

IntentOS is an intent-driven workspace for **SpectoV National Hackathon 2026 (SNH-WD-05)**. Users describe a goal in the Intent Console. IntentOS turns it into a permitted workflow, executes the server and UI actions, verifies the result, and records the run in Activity. The demo uses synthetic records.

- [Open IntentOS](https://intentos-snh26.vercel.app)
- [Backend health](https://intentos-snh26-api.onrender.com/health)
- [Deployed frontend source](https://github.com/ArushiShetty/IntentOS/commit/a4d952ee01ae3cbaebb1da12236aa1cce3d1274e)
- [Deployed backend source](https://github.com/ArushiShetty/IntentOS/commit/4ea163112657b05026cdffecf38acd73c7dab657)

## Evaluator access

Open [Sign in](https://intentos-snh26.vercel.app/login) in a fresh browser session and use the restricted synthetic account supplied by the submission owner. `viewer@intentos.local` is for read-only evaluation. `operator@intentos.local` can preview approval-gated writes. The owner shares passwords separately. Use disposable fixtures to approve changes. In the shared evaluator workspace, cancel any write preview you open.

1. Run `Find why PAY-SYN-1001 failed.` and inspect the selected payment and its failure reason.
2. Run `Show its related support ticket.` to check contextual follow-up. Open the Workflow Inspector or Activity to see the recorded outcome.
3. Run `Compare three laptops under INR 80,000.` or `Prepare a report using last month's data.` For reports, export the CSV from the result view.

[Evaluator guide](docs/EVALUATOR_AND_DEMO_GUIDE.md) ? [Manual acceptance checklist](MANUAL_TEST_CHECKLIST.md)

## Architecture and features

| Layer | Implementation |
| --- | --- |
| Workspace | React, TypeScript and Vite provide Intent Studio and the Products, Payments, Support, Reports and Activity views. |
| Interpretation | FastAPI resolves supported objectives and validates contextual record references. Gemini is optional. Explicit supported language is required for write intent. |
| Planning | Dijkstra finds the minimum configured action cost over registered actions with nonnegative costs, role filtering, relevance pruning and a 2,000-state search bound. The inspector compares equivalent plans from fresh and reusable application state. |
| Execution and audit | Server checks bind the scope and approval to the stored plan. Server verification checks outcomes, and an allowlisted UI dispatcher acknowledges rendered destinations. Supabase Auth and workspace membership enforce access. Migration 006 scopes direct audit reads and reserves ticket and audit writes for the API. |

[Architecture](docs/ARCHITECTURE.md) ? [Extensibility and inventory adapter](docs/EXTENSIBILITY.md) ? [Registering a service](docs/ADDING_A_SERVICE.md)

## Local setup

From the canonical checkout at `C:\intentos\IntentOS`, use Python 3.11 and Node.js with npm. Copy the environment templates to `backend/.env` and `frontend/.env` only if you need overrides. For the local SQLite and dev-auth mode, leave the Supabase keys blank. Set `VITE_API_URL=http://localhost:8000` and leave the frontend Supabase values blank. Keep private environment files out of Git. Apply Supabase migrations 001 through 006 in order only when provisioning a fresh hosted database.

```powershell
# Terminal 1
Set-Location C:\intentos\IntentOS\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000

# Terminal 2
Set-Location C:\intentos\IntentOS\frontend
npm ci
npm run dev
```

## Validation and benchmarks

- The validated release passed **125 backend tests**, TypeScript, the production build and Chromium acceptance. Backend coverage was **76% combined**, **97% planner** and **91% executor**. Hosted smoke tests verified role and workspace isolation, approval cancellation, persisted resolution and scoped audit visibility. The final production checks also covered desktop, tablet and mobile routing, session restoration, exact approval preview and cancellation, CSV contents and a payment plan that went from five steps to zero with reusable view state. [Test report and reproduction commands](TEST_REPORT.md)
- The local SQLite benchmark measured 1K, 10K and 100K synthetic transactions with three warmups and 20 samples per operation. All 420 measured samples passed. Median and nearest-rank p95 are reported per operation. A separate CPU-only run measured planner performance through 4,028 actions. The SQLite results describe local behavior. Hosted PostgreSQL query plans and scale timings remain unverified. [Methodology and results](docs/SCALE_BENCHMARK_RESULTS.md) ? [Raw results](docs/SCALE_BENCHMARK_RESULTS.csv)

## Hosting and known limitations

Vercel Hobby serves the frontend. Render Free runs the backend and may sleep after inactivity, so allow the first request to warm up before a demo. Gemini rejects the Render-hosted requests with HTTP 400 for the request location. The tested production paraphrases used deterministic fallback. The same structured requests succeeded locally. The supported deterministic objectives above provide a reliable demo path. The designated evaluator should complete a fresh-session sign-in before submission.

## AI assistance

AI tools assisted with development, visual refinement, release integration and testing. Gemini is an optional runtime interpretation provider with structured output. Server-side authorization and approval govern execution. [Third-party and AI disclosure](docs/THIRD_PARTY_DISCLOSURE.md)
