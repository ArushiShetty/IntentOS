# IntentOS Local SQLite Scale Benchmark

- **Environment:** Python 3.11.9 · Windows 10 · SQLite :memory: TestClient (isolated benchmark, zero Gemini/network latency)
- **Warm-up count:** 3 per operation · **Measurement samples:** 20 per operation
- **Peak process resident memory:** 194.5 MiB across the entire run, including fixture creation and the API runtime.
- **Method:** Python wall-clock time with a nearest-rank p95. Planner timings measure CPU execution only. API timings include FastAPI and the local SQLite repository. Duplicate protection measures a group of ten requests. These runs provide no production PostgreSQL or browser timings.

| Tx Dataset | Products / Tickets | Operation | Warm-up | Samples | Median (ms) | p95 (ms) | Errors | Notes |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| 1,000 | 150 / 150 | Payment list search with a full reference (API) (`GET /transactions?search=<ref>&limit=50`) | 3 | 20 | 19.83 | 27.9 | 0 | Workspace-scoped substring search using a full reference; excludes planner time |
| 1,000 | 150 / 150 | Filtered payment query (API) (`GET /transactions?status=failed&min_amount_minor=100000&limit=50&offset=50`) | 3 | 20 | 13.02 | 14.47 | 0 | Workspace-filtered second page with a 50-row bound |
| 1,000 | 150 / 150 | Monthly report aggregation (API) (`GET /reports/monthly`) | 3 | 20 | 12.9 | 16.65 | 0 | Database-side aggregate rollup across range |
| 1,000 | 150 / 150 | Dijkstra workflow planning (Planner CPU only) (`plan_with_diagnostics(initial={}, goal={tx_detail_open})`) | 3 | 20 | 0.05 | 0.06 | 0 | Independent of DB row count (8 explored states) |
| 1,000 | 150 / 150 | Audit history retrieval (API) (`GET /runs?limit=25`) | 3 | 20 | 13.06 | 14.77 | 0 | Paginated 25-row workspace-scoped actor-attributed audit query |
| 1,000 | 150 / 150 | Batch-ticket eligibility plan (API + DB) (`POST /intents/interpret + POST /runs/plan (7d unresolved failures)`) | 3 | 20 | 34.25 | 79.95 | 0 | Computes exact unresolved failed scope + SHA-256 plan_hash without mutating DB |
| 1,000 | 150 / 150 | Duplicate-write protection (10 concurrent requests) (`POST /tickets`) | 3 | 20 | 81.16 | 116.01 | 0 | One created and nine conflicts per sample, each with an independent failed transaction |
| 10,000 | 500 / 1500 | Payment list search with a full reference (API) (`GET /transactions?search=<ref>&limit=50`) | 3 | 20 | 60.46 | 90.97 | 0 | Workspace-scoped substring search using a full reference; excludes planner time |
| 10,000 | 500 / 1500 | Filtered payment query (API) (`GET /transactions?status=failed&min_amount_minor=100000&limit=50&offset=50`) | 3 | 20 | 23.06 | 36.77 | 0 | Workspace-filtered second page with a 50-row bound |
| 10,000 | 500 / 1500 | Monthly report aggregation (API) (`GET /reports/monthly`) | 3 | 20 | 22.17 | 38.76 | 0 | Database-side aggregate rollup across range |
| 10,000 | 500 / 1500 | Dijkstra workflow planning (Planner CPU only) (`plan_with_diagnostics(initial={}, goal={tx_detail_open})`) | 3 | 20 | 0.06 | 0.06 | 0 | Independent of DB row count (8 explored states) |
| 10,000 | 500 / 1500 | Audit history retrieval (API) (`GET /runs?limit=25`) | 3 | 20 | 11.73 | 14.03 | 0 | Paginated 25-row workspace-scoped actor-attributed audit query |
| 10,000 | 500 / 1500 | Batch-ticket eligibility plan (API + DB) (`POST /intents/interpret + POST /runs/plan (7d unresolved failures)`) | 3 | 20 | 37.9 | 75.13 | 0 | Computes exact unresolved failed scope + SHA-256 plan_hash without mutating DB |
| 10,000 | 500 / 1500 | Duplicate-write protection (10 concurrent requests) (`POST /tickets`) | 3 | 20 | 113.68 | 186.08 | 0 | One created and nine conflicts per sample, each with an independent failed transaction |
| 100,000 | 500 / 1500 | Payment list search with a full reference (API) (`GET /transactions?search=<ref>&limit=50`) | 3 | 20 | 405.53 | 517.82 | 0 | Workspace-scoped substring search using a full reference; excludes planner time |
| 100,000 | 500 / 1500 | Filtered payment query (API) (`GET /transactions?status=failed&min_amount_minor=100000&limit=50&offset=50`) | 3 | 20 | 105.83 | 155.06 | 0 | Workspace-filtered second page with a 50-row bound |
| 100,000 | 500 / 1500 | Monthly report aggregation (API) (`GET /reports/monthly`) | 3 | 20 | 139.67 | 295.4 | 0 | Database-side aggregate rollup across range |
| 100,000 | 500 / 1500 | Dijkstra workflow planning (Planner CPU only) (`plan_with_diagnostics(initial={}, goal={tx_detail_open})`) | 3 | 20 | 0.05 | 0.06 | 0 | Independent of DB row count (8 explored states) |
| 100,000 | 500 / 1500 | Audit history retrieval (API) (`GET /runs?limit=25`) | 3 | 20 | 15.76 | 20.5 | 0 | Paginated 25-row workspace-scoped actor-attributed audit query |
| 100,000 | 500 / 1500 | Batch-ticket eligibility plan (API + DB) (`POST /intents/interpret + POST /runs/plan (7d unresolved failures)`) | 3 | 20 | 90.03 | 101.45 | 0 | Computes exact unresolved failed scope + SHA-256 plan_hash without mutating DB |
| 100,000 | 500 / 1500 | Duplicate-write protection (10 concurrent requests) (`POST /tickets`) | 3 | 20 | 75.69 | 94.12 | 0 | One created and nine conflicts per sample, each with an independent failed transaction |
