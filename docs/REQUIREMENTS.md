# Requirements and acceptance criteria
Version 0.1 — 2026-12-01. All requirements below are planned unless explicitly marked otherwise.
Official challenge: https://snh.hiringspectov.com/tracks/web-dev/#snh-wd-05
Official rules: https://snh.hiringspectov.com/rules/
Goal: an intent-native web workspace that selects a shortest valid workflow, operates on actual application state, and is not a chatbot overlay.

| ID | P0 requirement | Acceptance evidence |
|---|---|---|
| R1 | Interpret user objective into typed intent | Multiple phrasings, context references, missing-field clarification, unsupported requests rejected |
| R2 | Dynamically find lowest-cost permitted action path | Compare alternative paths, validated context shortens plan, impossible goal returns no plan; planner unit and integration tests |
| R3 | Validate authorization | Viewer denied mutation at planning AND execution; cross-workspace access denied |
| R4 | Perform real app actions | Create a ticket against a seeded transaction; reload and see persistent row |
| R5 | Verify postconditions | Independent read confirms expected row, workspace and transaction; failure must not show success |
| R6 | Recover or clarify | Inject a controlled transient error in demo workspace only; safe retry or alternative path; no duplicate writes; missing payment prompts clarification |
| R7 | Persistent history | Run and step events visible after reload, scoped to authorized workspace |

## Product scope
Users: payment operations analysts (viewer) and operators (read + create ticket). No actual payments, refunds, card data or production financial integration. Synthetic records visibly labelled. Manual transactions table/detail and ticket creation establish baseline. Intent Canvas renders structured interpretation, plan, approvals, progress and real result panels. Global intent bar can pass current transaction context, validated on server. P0 goals: investigate a failed payment; list/group failed payments for a date range; create missing tickets for specified failed payments. P1: monthly CSV report and product comparison if P0 passes. P2: light mode, extra modules, advanced effects. Do not imply unsupported arbitrary websites are controllable.

## Nonfunctional requirements
Server verifies identity and membership on every protected request. Do not trust frontend roles or state, never send keys to browser or raw payment identifiers to LLM unnecessarily. Scope every operation by workspace; database constraints prevent duplicate tickets. Human approval bound to immutable plan, actor, target IDs and expiry; recheck on execution. No LLM-generated SQL or executable code. Keyboard accessible UI, reduced motion, responsive layouts, meaningful errors and loading states. Chrome hero only; flat readable workspace. Measure actual latency, actions and human interactions separately; no fabricated numbers. Maintain reproducible lockfiles, README and disclosures.
