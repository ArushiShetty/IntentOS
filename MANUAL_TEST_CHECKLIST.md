# IntentOS manual acceptance

Use seeded synthetic data in a disposable workspace. Keep the browser console open, and check Activity after any workflow with an expected audit record. Restore clean fixtures between write scenarios. Record the browser, viewport, date, commit and result for each row. The boxes below are for manual execution.

| Run | Exact objective | Starting state and role | Expected result and manual verification |
| --- | --- | --- | --- |
| [ ] | `Find why payment PAY-SYN-1001 failed.` | Operator on Overview with an unselected payment | Payments opens and highlights `PAY-SYN-1001`. Compare the diagnosis and reference with the stored record. Check that execution and destination acknowledgment are visible. |
| [ ] | `Find why payment PAY-SYN-1001 failed.` | Same operator with that payment already open and loaded | Verify that the Inspector shows equivalent planner goals, lower cost, reused facts and redundant navigation skipped. Clear objective reference first to verify that view-state reuse still works. |
| [ ] | `Show its related support ticket.` | Operator after investigating seeded `PAY-SYN-1002` with references enabled | Support opens the linked case. Compare the payment reference in the context chip and detail panel. Verify that looking up the ticket performs no write. |
| [ ] | `Open the ticket linked to PAY-SYN-1002.` | Operator with `PAY-SYN-1001` stored in objective context | Confirm the explicit `PAY-SYN-1002` reference wins. Then clear context and submit `Show its related support ticket.` again. Expect clarification and no new selection. |
| [ ] | `Find why PAY-SYN-1001 and PAY-SYN-1002 failed.` | Operator on any page | Confirm the app asks for one record and leaves navigation and data alone. |
| [ ] | `Find why PAY-SYN-999999 failed.` | Any permitted role | Confirm the app asks for a valid payment reference. Check that it does not render a fabricated result. |
| [ ] | `Show related ticket for PAY-SYN-1003.` | Operator with no ticket linked to that payment | Verify that the result indicates no linked ticket and no mutating control runs automatically. |
| [ ] | `Compare three laptops under INR 1.` | Viewer on Products | Verify the app reports zero eligible products and requests a revised constraint. No comparison should contain fabricated products. |
| [ ] | `Compare three laptops under INR 80,000.` | Viewer on Overview | Confirm three eligible products appear in the comparison. Inspect price and category against the catalog. Use Tab and Enter to inspect and close the view. |
| [ ] | `Prepare a report for Feb 31, 2026.` | Any permitted role | Expect date clarification. Then submit `Prepare a report for February 2026.` and verify the UTC month and export headers. |
| [ ] | `Show the weather in Delhi.` | Any permitted role | Confirm unsupported service feedback with no navigation or write. |
| [ ] | `Resolve this ticket.` | Operator on an open seeded ticket with its reference enabled | Preview exactly one record and check the payment and ticket status. Cancel and confirm the ticket is still open and the cancellation appears in Activity. |
| [ ] | `Resolve this ticket.` | Operator on a separate open seeded ticket with its reference enabled | Approve the exact one-record preview. Reload Support, confirm persistence and review the verification and audit events. Submit again to verify the resolved ticket stays unchanged. |
| [ ] | `Resolve this ticket.` | Viewer on an open seeded ticket with its reference enabled | Confirm the resolution suggestion is absent, the objective is blocked and no approval or change is recorded for the ticket. |
| [ ] | `Prepare monthly report.` | Operator in disposable local development | Temporarily interrupt the isolated backend request using browser network controls. Verify error feedback. Restore connectivity and retry the same objective. Confirm report totals and CSV export both work. |
| [ ] | `Open the ticket linked to PAY-SYN-1002.` | User in another workspace, or a user signed in after switching accounts | Expect clarification if the record is outside the account's workspace. Confirm the preceding account's reference is absent. |

Repeat the read-only navigation and comparison scenarios at 1440, 768, 390 and 320 pixels. Check visible focus, no horizontal overflow and no unexpected console errors. Repeat with reduced motion and verify that looping decorative motion stops.
