# IntentOS — Your goals. Not menus.
SNH-WD-05 | Obsidian Iris Chrome | Payment operations

Intent-native SaaS workspace built with React, TypeScript, Vite, FastAPI, Pydantic, deterministic Dijkstra workflow planning, Google GenAI (`gemini-2.5-flash`), and Supabase PostgreSQL + Auth. All payment records are synthetic.

## Windows PowerShell setup

Use separate terminals from `C:\intentos\IntentOS`:

```powershell
# Terminal 1 — Backend (http://localhost:8000)
cd C:\intentos\IntentOS\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

```powershell
# Terminal 2 — Frontend (http://localhost:5173)
cd C:\intentos\IntentOS\frontend
npm install
npm run build
npm run dev
```

## Live Supabase & Gemini setup

1. Copy `backend/.env.example` to `backend/.env` and `frontend/.env.example` to `frontend/.env` (never commit `.env` files).
2. Apply `supabase/migrations/001_initial.sql`, `002_rls_policies.sql`, and `003_seed_demo.sql` in order via the Supabase SQL Editor.
3. Run `.\.venv\Scripts\python.exe scripts/setup_supabase_demo.py` (with `DEMO_USER_PASSWORD` set in your shell) to provision the 4 synthetic test accounts (`admin`, `operator`, `viewer`, `isolated`).
4. Open http://localhost:5173 and http://localhost:8000/docs.
