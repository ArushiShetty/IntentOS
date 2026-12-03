# Third-Party & AI Disclosure

- **Development assistance:** Antigravity (architecture, backend/frontend implementation, test automation), Manus (planned visual design integration), ChatGPT/Claude/Perplexity (initial starter planning). All generated code was reviewed, tested, and verified in this repository.
- **Backend runtime & packages (`backend/requirements.lock`):** Python 3.11.9, FastAPI `0.165.0`, Starlette `1.10.0`, Pydantic `2.14.4`, Uvicorn `0.55.0`, HTTPX `0.29.0`, PyJWT `2.15.1`, `google-genai` `1.75.0`, `python-dotenv` `1.2.4`.
- **Test & benchmark tools:** Pytest `9.2.0`, Playwright `1.65.3` (Chromium).
- **Frontend runtime & packages (`frontend/package-lock.json`):** React `19`, React DOM `19`, Motion `12`, Vite `6.4.6`, TypeScript `~5.7.0`.
- **Cloud services:** Supabase (PostgreSQL + Auth + PostgREST), Google Gemini (`gemini-2.5-flash`).
- **Dataset:** 100% synthetic payment, product, and support ticket records (`PAY-SYN-*`, `LAP-SYN-*`, `PGW-SYN-*`, `TRS-SYN-*`, `POS-SYN-*`). No real customer PII, cardholder data, or live financial transactions exist in this system.
