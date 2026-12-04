# Third-Party & AI Disclosure

- **Development assistance:** Antigravity (architecture, backend/frontend implementation, test automation), Manus (planned visual design integration), ChatGPT/Claude/Perplexity (initial starter planning). All generated code was reviewed, tested, and verified in this repository.
- **Backend runtime & packages (`backend/requirements.lock`):** Python 3.11.9, FastAPI `0.165.0`, Starlette `1.10.0`, Pydantic `2.14.4`, Uvicorn `0.55.0`, HTTPX `0.29.0`, PyJWT `2.15.1`, `google-genai` `1.75.0`, `python-dotenv` `1.2.4`.
- **Test & benchmark tools:** Pytest `9.2.0`, Playwright `1.65.3` (Chromium).
- **Frontend runtime & packages (`frontend/package.json`):** React `19`, React DOM `19`, Three.js (`^0.187.0`, MIT), `@react-three/fiber` (`^9.8.2`, MIT), `@react-three/drei` (`^10.7.9`, MIT, excluded from production sculpture bundle via procedural `PMREMGenerator` environment), `lenis` (`^1.3.30`, MIT), `gsap` (`^3.15.1`, GSAP Standard "no charge" license), `@gsap/react` (`^2.1.2`, GSAP Standard "no charge" license), `lucide-react` (`^1.87.0`, ISC), `motion` (`^12.0.0`, MIT), Vite `^6.0.0` (MIT), TypeScript `~5.7.0` (Apache-2.0), Space Grotesk / Geist / Geist Mono webfonts.
- **Cloud services:** Supabase (PostgreSQL + Auth + PostgREST), Google Gemini (`gemini-2.5-flash`).
- **Dataset:** 100% synthetic payment, product, and support ticket records (`PAY-SYN-*`, `LAP-SYN-*`, `PGW-SYN-*`, `TRS-SYN-*`, `POS-SYN-*`). No real customer PII, cardholder data, or live financial transactions exist in this system.
