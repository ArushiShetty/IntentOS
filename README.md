# IntentOS

**Your goals. Not menus.**

**Live application** [intentos-snh26.vercel.app](https://intentos-snh26.vercel.app) · [Oregon API health](https://intentos-snh26-api-oregon.onrender.com/health) · [Final release](https://github.com/ArushiShetty/IntentOS/tree/snh26-oregon-receipts-final)

SpectoV National Hackathon 2026 (SNH'26) · Web Development · **SNH-WD-05**

## Overview

Investigating a failed payment, finding its support ticket, or preparing a report often means repeating searches across several screens. In IntentOS, users describe the goal in Intent Studio. The application resolves the request, plans actions within the user's permissions, opens the relevant workspace view, and records the verified outcome in Activity. All demo data is synthetic.

| Challenge | What to try |
| --- | --- |
| Investigate a failed payment | Find the failure reason for PAY-SYN-1001, then open its linked support ticket. |
| Compare three products | Compare three laptops under INR 80,000 in the same view. |
| Prepare a monthly report | Generate a report for the previous calendar month and export the CSV. |

## Evaluator access

Open the [sign-in page](https://intentos-snh26.vercel.app/login) in a fresh browser session. Request the designated synthetic account credentials from the submission owner through a private channel. The viewer account is read-only. The operator account can preview approval-gated changes. Cancel any write preview in the shared demo workspace.

1. Run `Find why PAY-SYN-1001 failed.` from Overview. Repeat it with the payment detail open to see the planner reuse the current state. Then run `Show its related support ticket.`
2. Run `Compare three laptops under INR 80,000.`
3. Run `Prepare a report using last month's data.` and select **Export CSV**.

See the [evaluator guide](docs/EVALUATOR_AND_DEMO_GUIDE.md) for the walkthrough and the [manual acceptance checklist](MANUAL_TEST_CHECKLIST.md) for additional scenarios.

## Production screenshots

![Intent Studio and the authenticated Overview workspace](docs/screenshots/production-studio.png)

[Public homepage](docs/screenshots/production-home.png) · [Desktop workspace](docs/screenshots/production-studio.png) · [Mobile workspace](docs/screenshots/production-mobile.png)

## Architecture

```mermaid
flowchart LR
  Studio["Intent Studio"] --> API["FastAPI: interpret and authorize"]
  API --> Plan["Dijkstra planner and action registry"]
  Plan --> Gate{"Approval required?"}
  Gate -->|Read-only or approved| Execute["Execute and verify"]
  Gate -->|Cancelled| Audit["Scoped Activity log"]
  Execute --> Data["Supabase PostgreSQL"]
  Execute --> UI["Allowlisted UI actions"]
  Execute --> Audit
  UI --> Audit
```

- **Workspace.** React, TypeScript, and Vite power Intent Studio and the Products, Payments, Support, Reports, and Activity views.
- **Interpretation.** FastAPI validates contextual references and uses deterministic parsing and Gemini structured output. Writes require explicit supported intent and server-side approval.
- **Planning.** Dijkstra minimizes configured action cost across registered actions, with role filtering, relevance pruning, and a 2,000-state search bound. The inspector reports what the plan reused. The verified payment example took five steps from Overview and zero additional steps with the matching detail open.
- **Security and execution.** Supabase Auth provides identity. The API enforces workspace membership, roles, and the approved record scope. Supabase migration 006 scopes audit reads and reserves ticket and audit writes for the API. The executor verifies outcomes and the UI dispatcher acknowledges rendered destinations.
- **Extensibility.** New domains can register actions and supply adapters for execution and verification. The inventory adapter is a tested extension fixture. The five workspace modules above are deployed.

[Architecture details](docs/ARCHITECTURE.md) · [Extensibility and inventory fixture](docs/EXTENSIBILITY.md) · [Service registration](docs/ADDING_A_SERVICE.md)

## Local setup

Install Python 3.11, Node.js, and npm. Run these commands from the repository root in two terminals. Local development uses seeded SQLite and development sign-in by default.

**Backend**

```sh
cd backend
python -m venv .venv
```

Activate the virtual environment with `source .venv/bin/activate` on macOS or Linux, or `.\.venv\Scripts\Activate.ps1` in PowerShell. Then run the backend commands.

```sh
python -m pip install -r requirements.lock
python -m uvicorn app.main:app --reload --port 8000
```

**Frontend**

```sh
cd frontend
npm ci
npm run dev
```

Open [localhost:5173](http://localhost:5173). For local overrides, use [backend/.env.example](backend/.env.example) and [frontend/.env.example](frontend/.env.example) as references. Leave Supabase values unset for SQLite development and point `VITE_API_URL` to `http://localhost:8000`. Keep private environment files out of Git.

## Verification and benchmarks

- **Production verification.** The Oregon API and deployed browser verified genuine Gemini interpretation, authentication and workspace isolation, contextual follow-up, approval cancellation, scoped audit, and CSV export. The final receipt correction verified 52 authorized open tickets with 50 rows returned and 104 authorized failed payments with 100 rows returned in disposable fixtures. [Production results](TEST_REPORT.md#oregon-production-recovery) · [Final receipt checks](TEST_REPORT.md#final-receipt-count-correction)
- **Regression.** The release baseline passed 125 backend tests. The final receipt correction passed 97 targeted backend tests, TypeScript, the production build, and the deployed browser checks. [Test report](TEST_REPORT.md)
- **Local benchmarks.** SQLite runs at 1K, 10K, and 100K synthetic transactions passed all 420 measured samples. Each operation and dataset used three warmups and 20 samples. A separate CPU-only benchmark exercised the planner with 4,028 registered actions. These results describe local test conditions. Hosted PostgreSQL performance at those sizes remains unverified. [Methodology and results](docs/SCALE_BENCHMARK_RESULTS.md) · [Raw CSV](docs/SCALE_BENCHMARK_RESULTS.csv)

## Hosting and limitations

Vercel Hobby serves the frontend. Render Free in Oregon serves the API and may cold-start after inactivity. Deterministic interpretation remains available when Gemini is unavailable. Unsupported objectives may need to be restated using the supported workflows in the evaluator guide. Both production builds use [source revision `71ae825`](https://github.com/ArushiShetty/IntentOS/commit/71ae8254ed0d3d8af3f3ceb435e68ece57ea7beb).

## AI assistance

AI tools assisted with planning, implementation, visual refinement, testing, and release documentation. The running application uses Gemini for structured intent interpretation when available. Authorization, approval, and execution are enforced by the application. [Full AI and third-party disclosure](docs/THIRD_PARTY_DISCLOSURE.md)

## Author

**Arushi Shetty** is the individual project developer. Development was AI-assisted, as documented in the [AI and third-party disclosure](docs/THIRD_PARTY_DISCLOSURE.md).

Designed and developed for SpectoV National Hackathon 2026 — Web Development Track.

GitHub: [https://github.com/ArushiShetty](https://github.com/ArushiShetty)
