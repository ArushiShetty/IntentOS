# IntentOS — Your goals. Not menus.
SNH-WD-05 | Obsidian Iris Chrome | Multi-Service Intent Workspace

IntentOS is an intent-native web workspace built for **SpectoV National Hackathon 2026 (SNH-WD-05)**. Users express business goals across five registered services (**Products**, **Payments**, **Support**, **Reports**, **Activity**), and IntentOS dynamically computes the shortest valid workflow with Dijkstra, validates permissions, executes authorized actions, navigates the real UI, verifies postconditions, and logs an auditable trail with accurate actor attribution.

## Architecture & Key Decisions

- **Universal Intent Pipeline (`backend/app/intent.py`):** Uses a sub-millisecond deterministic fast path for unambiguous requests and **Google GenAI (`gemini-2.5-flash`)** Pydantic structured output for flexible paraphrases (`investigate_payment`, `filter_payments`, `open_linked_ticket`, `triage_failed_payments`, `list_tickets`, `resolve_ticket`, `monthly_report`, `compare_products`, `query_activity`, with explicit `unsupported` constraint rejection). Gemini never generates SQL, JavaScript, or executable commands.
- **Deterministic Dijkstra Planner (`backend/app/planner.py`, `backend/app/registry.py`):** Models application states as finite `frozenset[str]` facts and registered `ui` / `data` / `business` actions as transitions with nonnegative costs, backward relevance pruning, bounded state exploration (`max_expansions=2000`), and stale-context validation.
- **Server-Side Security (`backend/app/auth.py`):** Local Supabase JWKS JWT verification (`PyJWT`), fresh per-request PostgreSQL `memberships` lookup (`admin`, `operator`, `viewer`), workspace isolation, sliding-window rate limiting (`backend/app/ratelimit.py`), exact-scope approval confirmation & persistent run cancellation (`/runs/{id}/cancel`), and production guards (`APP_ENV=production` disables dev login and fault simulation).
- **Two-Layer Verification & Signature Workflow Graph (`backend/app/executor.py`, `frontend/src/components/Inspector.tsx`):** Separates `server_verified` DB outcomes from `dispatched_to_client` and `ui_confirmed` (`/runs/{id}/ui-ack`) client navigation states, surfaced progressively via a compact outcome receipt, a connected numbered execution graph (`Planned`, `Running`, `Completed`, `Skipped`, `Awaiting approval`, `Failed`, `Blocked`), and collapsible technical diagnostics.
- **Allowlisted Frontend Dispatcher (`frontend/src/uiDispatcher.ts`):** Executes only typed UI actions (`NAVIGATE_TO_SERVICE`, `SET_TRANSACTION_FILTERS`, `SELECT_TRANSACTION`, `OPEN_TRANSACTION_DETAIL`, `SET_PRODUCT_FILTERS`, `SELECT_PRODUCTS`, `OPEN_COMPARISON`, `SET_REPORT_DATE_RANGE`, `OPEN_REPORT`, `OPEN_SUPPORT`, `SELECT_TICKETS`, `OPEN_ACTIVITY`, `SET_ACTIVITY_FILTERS`).

## Windows PowerShell Setup

```powershell
# Terminal 1 — Backend (http://localhost:8000)
cd C:\intentos\IntentOS\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000

# Terminal 2 — Frontend (http://localhost:5173)
cd C:\intentos\IntentOS\frontend
npm install
npm run build
npm run dev
```

## Database & Evaluator Access

1. Copy `backend/.env.example` → `backend/.env` and `frontend/.env.example` → `frontend/.env` (never commit `.env`).
2. Apply migrations in order via Supabase SQL Editor: `001_initial.sql` → `002_rls_policies.sql` → `003_seed_demo.sql` → `004_products.sql` → `005_scale_indexes.sql`.
3. Provision synthetic test accounts via `.\.venv\Scripts\python.exe scripts/setup_supabase_demo.py` (with `DEMO_USER_PASSWORD` set in shell).
4. **Evaluator isolation:** Use restricted synthetic accounts (`operator@intentos.local`, `viewer@intentos.local`, `isolated@intentos.local`) in separate synthetic workspaces; never expose shared admin credentials publicly.
5. For isolated 2,000-tx / 150-product / 200-ticket local seeding: `.\.venv\Scripts\python.exe scripts/seed_realistic_dataset.py`.
