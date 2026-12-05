# IntentOS Scale Benchmark Results (1,000 vs 10,000 Transactions)

- **Environment:** Python 3.11.9 · Windows 10 · SQLite :memory: TestClient (isolated benchmark, zero Gemini/network latency)
- **Dataset labels:** Synthetic rows added to the default demo seed. The previously named exact-reference API case supplies a full reference to list substring search.
- **Warm-up count:** 3 per operation · **Measurement samples:** 20 per operation
- **Separation note:** Planner timings measure `plan_with_diagnostics` CPU execution only; API timings measure FastAPI + repository execution; full browser UI latency (including live Supabase Postgres + network + React/DOM ack) is measured separately in Playwright (`TEST_A_AND_O` = `3,760.6 ms`).

| Tx Dataset | Products / Tickets | Operation | Warm-up | Samples | Median (ms) | p95 (ms) | Errors | Notes |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| 1,000 | 150 / 150 | Payment list search with a full reference (API) (`GET /transactions?search=<ref>&limit=50`) | 3 | 20 | 36.59 | 118.92 | 0 | Workspace-scoped substring search using a full reference; excludes planner time |
| 1,000 | 150 / 150 | Filtered payment query (API) (`GET /transactions?status=failed&min_amount_minor=1000000&limit=50`) | 3 | 20 | 30.93 | 104.39 | 0 | Server-side filtered + 50-row bounded pagination |
| 1,000 | 150 / 150 | Monthly report aggregation (API) (`GET /reports/monthly`) | 3 | 20 | 24.65 | 121.97 | 0 | Database-side aggregate rollup across range |
| 1,000 | 150 / 150 | Dijkstra workflow planning (Planner CPU only) (`plan_with_diagnostics(initial={}, goal={tx_detail_open})`) | 3 | 20 | 0.07 | 0.14 | 0 | Independent of DB row count (8 explored states) |
| 1,000 | 150 / 150 | Audit history retrieval (API) (`GET /runs?limit=25`) | 3 | 20 | 29.16 | 117.56 | 0 | Paginated 25-row workspace-scoped actor-attributed audit query |
| 1,000 | 150 / 150 | Batch-ticket eligibility plan (API + DB) (`POST /intents/interpret + POST /runs/plan (7d unresolved failures)`) | 3 | 20 | 141.51 | 250.64 | 0 | Computes exact unresolved failed scope + SHA-256 plan_hash without mutating DB |
| 10,000 | 500 / 1500 | Payment list search with a full reference (API) (`GET /transactions?search=<ref>&limit=50`) | 3 | 20 | 254.78 | 400.94 | 0 | Workspace-scoped substring search using a full reference; excludes planner time |
| 10,000 | 500 / 1500 | Filtered payment query (API) (`GET /transactions?status=failed&min_amount_minor=1000000&limit=50`) | 3 | 20 | 79.03 | 218.41 | 0 | Server-side filtered + 50-row bounded pagination |
| 10,000 | 500 / 1500 | Monthly report aggregation (API) (`GET /reports/monthly`) | 3 | 20 | 90.27 | 126.09 | 0 | Database-side aggregate rollup across range |
| 10,000 | 500 / 1500 | Dijkstra workflow planning (Planner CPU only) (`plan_with_diagnostics(initial={}, goal={tx_detail_open})`) | 3 | 20 | 0.11 | 0.18 | 0 | Independent of DB row count (8 explored states) |
| 10,000 | 500 / 1500 | Audit history retrieval (API) (`GET /runs?limit=25`) | 3 | 20 | 61.42 | 334.84 | 0 | Paginated 25-row workspace-scoped actor-attributed audit query |
| 10,000 | 500 / 1500 | Batch-ticket eligibility plan (API + DB) (`POST /intents/interpret + POST /runs/plan (7d unresolved failures)`) | 3 | 20 | 181.96 | 373.42 | 0 | Computes exact unresolved failed scope + SHA-256 plan_hash without mutating DB |

### Concurrency Safety Verification
- 10 parallel `POST /tickets` writes targeting the same failed transaction at both `1,000` and `10,000` scale returned `201 Created` × `1` and `409 Conflict` × `9`.
