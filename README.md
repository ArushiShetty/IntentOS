# IntentOS

**Your goals. Not menus.**

**Live application** [intentos-snh26.vercel.app](https://intentos-snh26.vercel.app) · [Oregon API health](https://intentos-snh26-api-oregon.onrender.com/health) · [Demo video](https://www.youtube.com/watch?v=VBptJXL1lSQ) · [Final release](https://github.com/ArushiShetty/IntentOS/tree/snh26-oregon-receipts-final)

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
flowchart TD
  subgraph Client["React and TypeScript frontend"]
    Console["Intent Console and application state"]
    Dispatch["Allowlisted UI dispatcher"]
  end
  subgraph Server["FastAPI backend"]
    Auth["Supabase JWT, RBAC and workspace scope"]
    Interpret["Deterministic parser, Gemini 2.5 Flash and fallback"]
    Objective["Structured objective and contextual reference resolution"]
    Registry["Action registry: preconditions, effects, roles and costs"]
    Plan["Dijkstra minimum-cost workflow planner"]
    Gate{"Sensitive operation?"}
    Approval["Explicit approval of the stored scope"]
    Execute["Authorized executor"]
    Verify["Server verification"]
    Recovery["Failure handling and eligible read retry"]
    Audit["Scoped audit events"]
  end
  Data[("Supabase PostgreSQL and RLS")]

  Console --> Auth --> Interpret --> Objective --> Plan
  Objective -->|"Resolve records in scope"| Data
  Registry --> Plan --> Gate
  Gate -->|"Read-only"| Execute
  Gate -->|"Approval required"| Approval
  Approval -->|"Approved"| Execute
  Approval -->|"Cancelled"| Audit
  Execute -->|"Read or apply approved changes"| Data
  Execute --> Verify
  Verify -->|"Read back applicable outcomes"| Data
  Execute -->|"Typed UI commands"| Dispatch
  Dispatch -->|"UI acknowledgement via FastAPI"| Audit
  Execute -->|"Run and step events"| Audit
  Verify --> Audit
  Execute -->|"Failure"| Recovery --> Audit
  Audit --> Data
```

1. **Interpret.** Intent Studio sends the objective and application state. FastAPI authenticates the actor, tries deterministic parsing, and uses Gemini structured output for some unfamiliar expressions. It validates the objective and resolves references against workspace records. Ambiguous requests can return a clarification.
2. **Plan.** The registry defines action preconditions, effects, permissions, and nonnegative costs. Dijkstra minimizes configured cost after role filtering and relevance pruning, with a 2,000-state search bound. Verified application state can satisfy some or all of the goal.
3. **Approve and execute.** The server stores the plan, exact write scope, hash, and expiry. Sensitive workflow writes require approval. Execution rechecks the stored plan, current role, and applicable state before acting. Cancellation records the decision without executing the write.
4. **Verify and record.** Server actions verify outcomes independently. The frontend applies allowlisted UI commands and acknowledges the visible destination separately. The API records both as scoped audit events. Eligible failed read workflows can be retried.

**Extensibility.** New domains can register actions and supply adapters for execution and verification. The inventory adapter is a tested extension fixture. Products, Payments, Support, Reports, and Activity are deployed. Supabase migration 006 scopes audit reads and reserves ticket and audit writes for the API.

[Architecture details](docs/ARCHITECTURE.md) · [Extensibility and inventory fixture](docs/EXTENSIBILITY.md) · [Service registration](docs/ADDING_A_SERVICE.md)

### Repository structure

```text
frontend/                 React workspace, API client, UI dispatcher and Vite build
  src/                    Application views and state
  vercel.json             Frontend build and SPA routing configuration
backend/
  app/                    FastAPI routes, interpreter, planner, executor and repositories
  tests/                  Automated backend regression tests
  scripts/                Playwright, smoke tests and benchmark runners
  requirements.lock       Locked Python dependencies
supabase/
  migrations/             Schema, seed data, indexes and RLS policies
  tests/                  SQL audit policy assertions
docs/                     Architecture, evaluator guide, screenshots and benchmark artifacts
render.yaml               Backend deployment template
TEST_REPORT.md            Validation evidence and reproduction commands
```

## API documentation

[Swagger UI](https://intentos-snh26-api-oregon.onrender.com/docs) · [ReDoc](https://intentos-snh26-api-oregon.onrender.com/redoc) · [OpenAPI JSON](https://intentos-snh26-api-oregon.onrender.com/openapi.json) · [Route source](backend/app/main.py)

| Operation | Method and path |
| --- | --- |
| Readiness | `GET /health` |
| Identity and overview | `GET /auth/me`, `GET /overview` |
| Interpret and plan | `POST /intents/interpret`, `POST /runs/plan` |
| Execute, approve, or cancel | `POST /runs/{run_id}/execute`, `POST /runs/{run_id}/approve`, `POST /runs/{run_id}/approve-and-execute`, `POST /runs/{run_id}/cancel` |
| Confirm UI actions | `POST /runs/{run_id}/ui-ack` |
| Read business data | `GET /transactions`, `GET /transactions/{transaction_id}`, `GET /tickets`, `GET /products`, `GET /products/{product_id}`, `GET /reports/monthly`, `GET /reports/monthly.csv` |
| Read audit history | `GET /runs`, `GET /runs/{run_id}`, `GET /runs/{run_id}/events` |

The documentation and health check are public. Business and workflow routes require a Supabase bearer JWT in production. The API checks workspace membership, validates any `X-Workspace-Id` override, and enforces role and run visibility. Viewer writes are denied.

Interpretation accepts `text` plus optional `context` and returns a typed objective or clarification. Planning accepts that `intent` plus optional application `context`. Workflow mutations return a `run` and `events`. UI acknowledgements send `confirmed_actions` and `route`, with optional payment and detail state. OpenAPI describes request fields, validation, and pagination; the route source documents response fields for routes without explicit response models.

Runs can be `planned`, `approved`, `running`, `completed`, `failed`, `blocked`, or `cancelled`. A blocked plan or failed execution can arrive in a successful HTTP response, so check the run status. Common HTTP errors include 401 for authentication, 403 for permission, 404 for records outside visible scope or missing records, 409 for invalid workflow transitions, and 422 for schema validation or unexpected acknowledgements.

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

- **Full backend regression.** **127/127 passed**, zero failures, one Starlette TestClient dependency deprecation warning, **17.06 seconds** in the local December 8, 2026 run. Earlier branch coverage was **97% for the planner** and **91% for the executor**. [Test report](TEST_REPORT.md) · [Reproduction commands](TEST_REPORT.md#reproduction)
- **Browser and production acceptance.** Chromium checks covered the workspace, context resolution, and state reuse. Hosted checks covered genuine Gemini interpretation and fallback, role-based authorization, workspace isolation, approval and cancellation, scoped audit, and CSV export. In production the same payment objective planned **five steps from Overview and zero additional steps** with the required state already satisfied. The final receipt check used disposable fixtures and verified 52 matching tickets with 50 returned, and 104 matching payments with 100 returned. [Production results](TEST_REPORT.md#oregon-production-recovery) · [Final receipt checks](TEST_REPORT.md#final-receipt-count-correction)
- **Controlled local benchmarks.** SQLite runs at **1,000, 10,000, and 100,000** synthetic transactions passed **420/420** measured samples. At 100K, the filtered second-page query reached **155.06 ms p95** and monthly report generation reached **295.40 ms p95**. A separate CPU-only planner benchmark at **4,028 registered actions** reached **7.4842 ms p95** in the slower tested scenario. These results exclude hosted network and LLM inference latency. [SQLite methodology and results](docs/SCALE_BENCHMARK_RESULTS.md) · [Raw CSV](docs/SCALE_BENCHMARK_RESULTS.csv) · [Planner benchmark](TEST_REPORT.md#scalability)

## Hosting and limitations

Vercel Hobby serves the frontend. Render Free in Oregon serves the API and may cold-start after inactivity. Both production builds use [source revision `71ae825`](https://github.com/ArushiShetty/IntentOS/commit/71ae8254ed0d3d8af3f3ceb435e68ece57ea7beb).

- **Automation scope.** Workflows use registered actions in IntentOS. Additional business domains need their own service adapters and action registrations. Deterministic, bounded search makes planning predictable within this scope.
- **Language coverage.** Some unfamiliar expressions depend on Gemini. A deterministic fallback covers supported objectives when Gemini is unavailable. Ambiguous or unsupported requests lead to clarification or safe rejection.
- **Write protection.** Explicit approval adds a confirmation step and protects the reviewed scope of sensitive operations.
- **Evidence.** The demonstration uses synthetic business data. Local benchmarks do not establish production throughput or concurrency. No formal user study has established productivity gains for IntentOS.

## Research context

These references provide business and academic context for the project.

- **Business motivation.** Murty, Dadlani, and Das (2022) studied application switching in operational work. Their findings frame the navigation friction IntentOS addresses by linking related steps within a workspace. [Harvard Business Review](https://hbr.org/2022/08/how-much-time-and-energy-do-we-waste-toggling-between-applications)
- **Goal-driven interfaces.** Cordioli and Matera (ACM Web Conference 2026) describe a component-based framework that assembles interfaces around expressed goals. IntentOS uses goals to plan actions across existing workspace views. [From Navigation to Intention](https://doi.org/10.1145/3774904.3792479)
- **Goal-driven navigation.** Nogueira and Cho (NeurIPS 2016) frame language-guided navigation as a benchmark over page graphs. For IntentOS, the search graph represents workspace states connected by registered business actions. [End-to-End Goal-Driven Web Navigation](https://arxiv.org/abs/1602.02261)
- **Typed actions.** Jiang et al. (ICML 2026) argue for typed actions with explicit behavior and traceable outcomes. IntentOS applies comparable principles through its action registry and allowlisted UI commands. [ICML position paper](https://proceedings.mlr.press/v306/jiang26bj.html)
- **Algorithmic foundation.** Dijkstra (1959) describes the shortest-path algorithm used by IntentOS to minimize the sum of registered action costs. [A Note on Two Problems in Connexion with Graphs](https://doi.org/10.1007/BF01386390)

## AI assistance

AI tools assisted with planning, implementation, visual refinement, testing, and release documentation. The running application uses Gemini for structured intent interpretation when available. Authorization, approval, and execution are enforced by the application. [Full AI and third-party disclosure](docs/THIRD_PARTY_DISCLOSURE.md)

## Author

**Arushi Shetty** is the individual project developer. Development was AI-assisted, as documented in the [AI and third-party disclosure](docs/THIRD_PARTY_DISCLOSURE.md).

Designed and developed for SpectoV National Hackathon 2026 — Web Development Track.

GitHub: [https://github.com/ArushiShetty](https://github.com/ArushiShetty)
