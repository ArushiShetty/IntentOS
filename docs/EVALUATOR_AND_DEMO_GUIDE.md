# IntentOS Evaluator, Synthetic Demo & Auth Onboarding Guide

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

## 3. Canonical Demonstration Objectives & Reference Data
Use **100% synthetic** records (`PAY-SYN-*`, `CAT-SYN-*`, `Synthetic*`):

| Scenario | Recommended Input / Objective | Expected Outcome |
| --- | --- | --- |
| **Known failed payment** | `Find why PAY-SYN-1001 failed.` | Navigates to `/app/transactions`, syncs exact-match table row + opens failure detail (`Gateway timeout`). |
| **Context optimization (0 extra steps)** | *(While `PAY-SYN-1001` detail is open)* `Why did this fail?` | Skips navigation & lookup (`0 extra steps`) using verified entity context. |
| **Existing linked ticket** | `Show me the ticket for PAY-SYN-1001.` | Resolves linked ticket, navigates to `/app/tickets`, opens ticket detail drawer. |
| **Payment without a ticket** | `Find why PAY-SYN-1005 failed.` *(or latest unticketed failed payment)* | Opens failed payment detail offering `Create support ticket` (operator/admin only). |
| **Product comparison** | `Compare three laptops under ₹80,000.` | Applies Laptop category + ₹80k max budget filter, selects 3 laptops, opens comparison table. |
| **Monthly report + CSV** | `Prepare a report using last month's data.` | Opens `/app/reports` for previous calendar month (`2026-11-01` to `2026-11-30`), matching CSV row count. |
| **Batch approval gate** | `Create support tickets for failed payments without tickets in the last 7 days.` | Computes exact eligible scope (`Failed - Already ticketed = Eligible`), waits for explicit confirmation. |
| **Permission denial** | *(Signed in as `viewer@intentos.local`)* Batch ticket creation above | Blocked before execution (`Permission denied` / read-only enforcement). |
| **Activity & attribution** | `Show my activity today.` / *(Admin)* `Show activity performed by Priya Nair.` | Opens `/app/history`, filters server-side with original actor attribution intact. |
| **Failure & safe recovery** | Transient backend fault on read-only workflow → click `Retry safely` | Surfacing recoverable error without false completion; retries cleanly into verified destination. |

---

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
