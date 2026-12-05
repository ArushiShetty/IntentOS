# IntentOS Deployment Checklist

## 1. Supabase Database Migrations (Apply in Order)
Run in Supabase Dashboard → SQL Editor:
1. `supabase/migrations/001_initial.sql`
2. `supabase/migrations/002_rls_policies.sql`
3. `supabase/migrations/003_seed_demo.sql`
4. `supabase/migrations/004_products.sql`
5. `supabase/migrations/005_scale_indexes.sql`
6. `supabase/migrations/006_api_owned_audit.sql`

For an existing project, apply only pending migrations. Migration 006 is required before exposing the release. It aligns direct database audit visibility with API permissions and reserves ticket and audit writes for the backend service role. The hosted test project was checked against the previous policy. The migration was verified in disposable PostgreSQL.

## 2. Backend Hosting (Render / Python 3.11)
- Root directory: `backend`
- Build command: `pip install -r requirements.lock`
- Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Health check: `GET /health`
- Production health returns `503` when the production auth, database or frontend-origin configuration is missing. Follow it with an authenticated read to verify connectivity.
- Required environment variables (set in host dashboard, never commit):
  - `APP_ENV=production`
  - `DEV_AUTH_MODE=false`
  - `SUPABASE_URL`
  - `SUPABASE_PUBLISHABLE_KEY`
  - `SUPABASE_SERVICE_ROLE_KEY`
  - `GEMINI_API_KEY`
  - `GEMINI_MODEL=gemini-2.5-flash`
  - `FRONTEND_ORIGIN=https://<your-frontend-domain>`

## 3. Frontend Hosting (Vercel / Vite)
- Root directory: `frontend`
- Build command: `npm run build`
- Output directory: `dist`
- SPA routing fallback: `frontend/vercel.json` (`/(.*) -> /index.html`)
- Git-triggered deploys for `main` and `release/snh26-candidate` are disabled in `frontend/vercel.json`. Deploy the approved commit manually when authorized.
- Required environment variables:
  - `VITE_API_URL=https://<your-backend-domain>`
  - `VITE_SUPABASE_URL`
  - `VITE_SUPABASE_PUBLISHABLE_KEY`

## 4. Post-Deploy Smoke Tests
1. `GET https://<backend>/health` → `{"status":"ok","production_mode":true,"auth_mode":"supabase_jwt","database_backend":"supabase_postgres"}`
2. Open `https://<frontend>/` (public homepage renders hero, orbital sculpture, 5 scenes cleanly without auth).
3. Open `https://<frontend>/app/overview` → redirects cleanly to `/login`.
4. Run `python -m scripts.smoke_live_readonly --env-file <authorized-env-file>` from `backend`. Run `python -m scripts.smoke_live_isolated --env-file <authorized-env-file> --allow-isolated-writes` only against the approved synthetic project. Confirm the isolated runner reports `HOSTED AUDIT RLS SCOPED` after migration 006.
5. Sign in as restricted evaluator/operator → submit `"Find why PAY-SYN-1001 failed."` → verify navigation to `/app/transactions`, detail panel, and Activity actor attribution.
6. Verify `simulate_transient_failure: true` returns `403` in production.
