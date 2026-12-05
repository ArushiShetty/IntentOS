# IntentOS architecture

The React workspace sends objectives to FastAPI. The API authenticates the caller and looks up workspace membership, resolves supported objectives, builds a plan over registered actions, and executes those actions within the caller’s scope. The repository is PostgreSQL through Supabase in deployment and SQLite for the local demo and tests.

## Two kinds of context

| Context | Used by | Validation |
| --- | --- | --- |
| Objective reference | Interpretation of phrases such as “its related support ticket” and “this ticket” | The console sends a typed payment or ticket UUID and observation time. The interpreter accepts a timezone-aware observation up to 15 minutes old, resolves the record in the authenticated workspace, and asks for clarification when the reference is missing, ambiguous, expired, or unavailable. An explicit reference or UUID in the objective takes precedence. |
| Application state | Planner reuse and client-side verification | The console sends the route, selection, and loaded-state facts separately. A payment detail claim must match the interpreted target looked up in the workspace. Explicit-context clients need a matching observation within 60 seconds to reuse the selected payment state. Navigation is a client view claim, and the dispatcher verifies the rendered destination before acknowledging UI actions. |

The reference chip is browser memory for the current signed-in session. It stores the record kind, UUID, display label and observation time. Clearing it disables reference inference and leaves the visible application state intact. It is cleared on sign-out, and expires in the console. Existing clients that omit the explicit reference switch retain the previous request contract. Run history still stores the submitted objective and plan; the optional reference object is not persisted with the run.

Contextual suggestions are deterministic. They use selected entities, available data and the current role, fill the normal Intent Console, and wait for submission. They do not grant permission or bypass approval.

## Planning and verification

The planner uses Dijkstra over immutable facts and registered actions with nonnegative costs, role filtering, backward relevance pruning and a default 2,000-state expansion limit. Costs are configured planner weights. The inspector displays selected steps, total cost, explored states, authorization, verification and audit events. When the same goal can be solved from a valid starting state without reusable view facts, the registry computes a second plan with the same action registry and role. Server-validated target bindings needed to define the goal are retained. The inspector shows actual costs, step counts and any skipped actions whose effects were already satisfied. A zero-step goal can still return current server data.

Reads and writes emit auditable execution events. The browser acknowledges only allowlisted UI actions and confirms navigation and rendered data. Approval previews show the operation and exact scope. Approval and execution bind to the stored plan hash, workspace, run owner or workspace administrator, current role and an expiry. A scoped ticket resolution conditionally updates its previewed status and independently reads back the result. A competing resolution or deleted record requires replanning. The transaction and ticket records stay workspace scoped.

## APIs and storage

The browser uses `/auth/me`, `/intents/interpret`, `/runs/plan`, `/runs/{id}/approve-and-execute`, `/runs/{id}/ui-ack`, business service routes and run history. `/health` is public. Gemini, when configured, supplies schema-constrained interpretation after deterministic rules. Supported ticket mutations require explicit language recognized by those rules. A model-only write classification triggers clarification. The application verifies record references, permissions and executable actions separately. The planner and executor do not run model-generated code.

Supabase ticket search filters ticket and linked-payment fields before paging. Activity filters objective text and matching actor IDs before paging and reports the count from PostgREST. Actor metadata still depends on the bounded Auth directory. Migration 006 enforces actor or workspace-admin audit visibility in direct database reads and reserves ticket and audit writes for the server. Report exports validate dates and report a range error above 20,000 rows.

See [Checkpoint 13 test results](../TEST_REPORT.md), [local scale benchmarks](SCALE_BENCHMARK_RESULTS.md) and [the extensibility example](EXTENSIBILITY.md#checkpoint-12-inventory-fixture).
