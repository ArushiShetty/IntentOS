# Checkpoint 12 validation and scalability

## Context and workflow checks

The isolated Playwright acceptance opens a seeded failed payment, clears the reference, checks that the pronoun then requires clarification, and reruns the explicit objective while the payment detail remains open. The inspector shows 0 steps and cost 0 with that view state, compared with 5 steps and cost 5 for the same payment goal without those facts. The acceptance then restores the reference, opens the linked ticket, stages the resolution suggestion without executing it, and verifies exact approval and the resulting ticket state. A viewer can read the same open ticket and receives no resolve suggestion or approval path.

Run locally from `backend` with the project environment and Playwright Chromium installed.

```powershell
python -m pytest -q
python scripts/playwright_checkpoint_12.py --screenshots ../checkpoint-12-screenshots
python -m scripts.benchmark_registry_growth
```

Run `npm run build` from `frontend` to type-check and build the production bundle. Browser and backend acceptance use seeded local SQLite and deterministic parsing. Live Supabase, Gemini and production load were outside this pass.

## Scalability audit

| Area | Evidence and bounds |
| --- | --- |
| Indexes and scoping | Supabase migrations 001 and 005 define workspace-first reference, status/date, amount/date, ticket state/date, product availability/price and run-date indexes. Foreign keys and unique keys include the workspace for ticket-to-transaction binding and duplicate protection. Repository calls scope records by authenticated workspace. The declarations were inspected in source. Production query plans were not collected. |
| Pagination and rendering | Transactions, Products and Tickets have API limits up to 200. Activity caps at 100. Primary frontend views use bounded result lists, including 50-payment and 50-ticket pages and 25 Activity rows. The frontend renders the current page, with bounded page sizes. The Playwright pass used seeded data. Large-list browser profiling was outside this pass. |
| Search and batch boundaries | Postgres transaction list search uses substring filters; a full reference entered in the list-search box still follows this path. The interpreter uses a separate workspace-scoped reference lookup. Postgres ticket and Activity free-text searches examine up to 200 candidates. Ticket free-text search does not currently honor full-result offsets on Postgres. Triage considers up to 200 failed rows, payment filtering intents return up to 100, and report CSV exports cap at 20,000 rows. These bounded paths can omit matches beyond their windows. |
| Planner | Role filtering and backward relevance pruning precede bounded Dijkstra. The registry-growth benchmark uses the existing planner directly. It holds the payment goal and expected plan constant while growing the action list. |
| Concurrency | Ticket uniqueness protects against duplicate creates. Run execution uses a conditional transition into running with optional workspace-unique idempotency keys. Cancellation only updates a still-planned run. Resolution conditionally updates the approved status, so only one of two competing plans can apply the open-to-resolved change. Regression includes separate approved runs and replay of the completed run. |
| Timeouts and failures | Supabase requests use a 10-second HTTPX timeout and Gemini requests use 15 seconds. Run failures are audited and approval-gated writes are not automatically replayed. The browser handles failed requests without showing successful execution. This pass did not add a cross-service end-to-end deadline, distributed rate limiter or production retry policy. |

## Benchmarks

The historical [1,000 and 10,000 transaction results](SCALE_BENCHMARK_RESULTS.md) use Python 3.11.9, Windows and in-memory SQLite through FastAPI TestClient. Each case has 3 warm-ups and 20 measured samples. The synthetic rows are added to the small default seed. The previously labeled exact-reference API case supplies a full reference to substring search. The raw data and timings are preserved. The script also checks 10 simultaneous requests for the same ticket at each scale, expecting one create and nine conflicts. The local comparison is not a production PostgreSQL estimate.

The registry-growth benchmark uses 5 warm-ups and 40 timed planner calls per case, a nearest-rank p95, and two scenarios. Irrelevant actions are pruned from the goal’s dependency cone. Relevant but unavailable actions have unmet preconditions. It checks that the selected plan, cost and explored states match the baseline after each timed call. Database, API, LLM and browser time are excluded.


### Registry growth run

Windows build 26300, Python 3.11.9. Five warm-ups and 40 measurements per row.

| Added action type | Total actions | States explored | Plan cost | Median (ms) | p95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Irrelevant | 28 | 8 | 5 | 0.0492 | 0.0650 |
| Irrelevant | 278 | 8 | 5 | 0.1343 | 0.2826 |
| Irrelevant | 1,028 | 8 | 5 | 0.4759 | 0.8004 |
| Irrelevant | 4,028 | 8 | 5 | 3.1482 | 5.0292 |
| Relevant and unavailable | 28 | 8 | 5 | 0.0635 | 0.0651 |
| Relevant and unavailable | 278 | 8 | 5 | 0.6284 | 0.7188 |
| Relevant and unavailable | 1,028 | 8 | 5 | 2.3998 | 3.1441 |
| Relevant and unavailable | 4,028 | 8 | 5 | 9.7477 | 12.5153 |

The unchanged states and plan cost apply to these two synthetic workloads. These actions did not create a larger reachable state space. CPU time still rose with the number of actions inspected.

### SQLite rerun

The existing suite also passed at both dataset sizes. All timed operations recorded zero errors, and both ten-request concurrency checks passed. In this rerun the payment list search with a full reference had medians of 22.12 ms and 84.68 ms, and the planner-only median was 0.07 ms for each size. These timings were measured locally on the same host while other validation was running.
