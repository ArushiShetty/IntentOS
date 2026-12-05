# IntentOS Evaluator, Synthetic Demo & Auth Onboarding Guide

[Open the live application](https://intentos-snh26.vercel.app) ? [Check Oregon API health](https://intentos-snh26-api-oregon.onrender.com/health) ? [Production verification](../TEST_REPORT.md#oregon-production-recovery)

The Oregon production API passed five unfamiliar read-only Gemini objectives. To show a live Gemini example, enter `Which card charges came back unsuccessful?` in Intent Studio. This opens filtered failed payments. The demo workflow below also uses deterministic interpretation for supported commands.

## 1. Organization Authentication & Workspace Provisioning Policy
IntentOS uses **Supabase Auth** (`PyJWT` local JWKS validation in `backend/app/auth.py`) paired with server-side PostgreSQL `memberships` enforcement (`workspace_id`, `role`).

- **No unrestricted public signup:** Sign-in is gated at `/login`; having an email domain does **not** grant workspace access without an authorized row in `public.memberships`.
- **No fake invitations:** Because an external transactional SMTP provider is not configured in this repository, self-serve email invitations are deliberately deferred. Provisioning is administrator-managed via `backend/scripts/setup_supabase_demo.py` or Supabase Dashboard + `public.memberships` SQL (`admin`, `operator`, or `viewer`).
- **Privilege escalation & RLS guards:** Users cannot alter their own roles or query other workspaces (`memberships_self_read` RLS allows reading only one's own membership row; cross-workspace reads/mutations fail at both FastAPI dependency validation and Supabase RLS).
- **Secrets isolation:** `SUPABASE_SERVICE_ROLE_KEY` and `GEMINI_API_KEY` exist solely on the backend server environment and never appear in the frontend bundle.

---

## 2. Synthetic Evaluator Accounts (No Credentials Embedded)
Store evaluator passwords out-of-band during submission; never commit passwords to Git.

| Persona | Synthetic Email | Role | Workspace | Capabilities |
| --- | --- | --- | --- | --- |
| Demo Administrator | `admin@intentos.local` | `admin` | Primary Demo Workspace | Full read/write across workspace + workspace-wide Activity audit + member filter |
| Demo Operator | `operator@intentos.local` | `operator` | Primary Demo Workspace | Read/navigate + approval-gated ticket creation & resolution + personal Activity |
| Demo Viewer | `viewer@intentos.local` | `viewer` | Primary Demo Workspace | Strictly read-only navigation, reports, comparison + personal Activity; writes denied |
| Isolated Tenant Check | `isolated@intentos.local` | `operator` | Evaluator Restricted Workspace | Isolated tenant with zero visibility into Primary Demo records |

---

## 3. Five-minute evaluator demo

Use the operator for steps 1?5 and a separate viewer session for step 6. Open the workflow inspector when comparing planner results. Only cancel write previews in the shared evaluator workspace.

| Step | Exact objective | What to show |
| --- | --- | --- |
| 1 | `Find why PAY-SYN-1001 failed.` | Start from Overview with no payment selected. Payments opens the highlighted record and shows the gateway-timeout diagnosis. |
| 2 | `Find why PAY-SYN-1001 failed.` | Run the identical objective while that payment detail is still open. The validated comparison is 5 planned actions at cost 5 from Overview and 0 additional actions at cost 0 with reusable state. |
| 3 | `Show its related support ticket.` | With the payment reference chip present, type the follow-up and open its linked ticket. |
| 4 | `Compare three laptops under INR 80,000.` | Show the three selected products and the comparison view. Then run `Prepare a report using last month's data.` and export the CSV. The date range moves with the calendar. |
| 5 | `Create support tickets for failed payments without tickets in the last 7 days.` | Review the exact scope and select **Cancel**. Eligibility changes as records age or get ticketed. A zero-result preview requires no write; the nonempty cancel path was verified with disposable fixtures. |
| 6 | `Create support tickets for failed payments without tickets in the last 7 days.` | Sign in as the viewer and show the read-only denial. |

Support lists are paginated at 50 rows. The workflow receipt uses its fetched row count, so it can understate the matching total. Demo the Support filter and pagination without using the receipt as an exact count.

### Technical walkthrough

| Code | What to show |
| --- | --- |
| [intent.py](../backend/app/intent.py) | `interpret_intent` and `IntentContextInput` separate objective references from application state. |
| [main.py](../backend/app/main.py) | `plan_run`, `approve_and_execute_run`, and `cancel_run` enforce the stored plan and approval scope. |
| [registry.py](../backend/app/registry.py) and [planner.py](../backend/app/planner.py) | `ACTION_SPECS`, `SERVICE_REGISTRY`, and `plan_with_diagnostics` show how action facts, permissions and costs produce a plan. |
| [executor.py](../backend/app/executor.py) and [auth.py](../backend/app/auth.py) | `execute_run`, `acknowledge_ui_actions`, and `authenticate_request` cover execution, verification, and workspace access. |
| [uiDispatcher.ts](../frontend/src/uiDispatcher.ts) and [destinationFocus.ts](../frontend/src/lib/destinationFocus.ts) | `dispatchUiActions` and `scheduleDestinationFocus` show allowlisted UI updates, acknowledgement and one-time destination focus. |
| [test_extensibility.py](../backend/tests/test_extensibility.py) | The isolated inventory fixture exercises an adapter with the same planner. |

## 4. Safe Synthetic Reset / Benchmark Reseed Procedure
1. **Isolated Local Demo Reset (SQLite):**
   ```powershell
   cd C:\intentos\IntentOS\backend
   .\.venv\Scripts\python.exe scripts\seed_realistic_dataset.py --workspace demo --target sqlite
   ```
2. **Optional 10k Scale Benchmark Workspace Seeding (Isolated `00000000-0000-4000-8000-000000000004`, dry-run first):**
   ```powershell
   .\.venv\Scripts\python.exe scripts\seed_realistic_dataset.py --workspace benchmark --target sqlite --dry-run
   ```
3. **Never expose reset scripts publicly** or run unapproved destructive resets against shared production workspaces.
