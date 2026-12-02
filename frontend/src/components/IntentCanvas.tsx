import { useEffect, useState } from 'react';

import { api } from '../api';
import { dispatchUiActions, type UiDispatchHandlers } from '../uiDispatcher';
import type {
  IntentContext,
  MonthlyReport,
  Product,
  Role,
  RunEvent,
  RunRecord,
  StructuredIntent,
  Transaction,
  UiActionCommand,
} from '../types';

interface IntentCanvasProps {
  role: Role;
  productionMode: boolean;
  contextTx: Transaction | null;
  detailOpen: boolean;
  currentRoute: string;
  initialRun?: RunRecord | null;
  initialEvents?: RunEvent[];
  dispatchHandlers: UiDispatchHandlers;
  onClearContextTx: () => void;
  onWriteCompleted: () => Promise<void>;
}

const EXAMPLE_INTENTS = [
  'Find why PAY-SYN-1001 failed.',
  'Investigate failed payments from the last 7 days and create tickets for unresolved cases.',
  "Prepare a report using last month's data.",
  'Compare these three products.',
];

const OBJECTIVE_TITLES: Record<string, string> = {
  investigate_payment: 'Investigate Failed Payment',
  triage_failed_payments: 'Triage Unresolved Failed Payments',
  monthly_report: 'Monthly Operations Report',
  compare_products: 'Compare Three Products',
  unsupported: 'Unsupported Request',
};

const STATUS_LABELS: Record<string, string> = {
  planned: 'Awaiting Approval',
  approved: 'Approved',
  running: 'Running',
  completed: 'Verified & Complete',
  failed: 'Needs Attention',
  blocked: 'Blocked',
  cancelled: 'Cancelled',
  verified: 'Verified',
  server_verified: 'Server Data Verified',
  dispatched_to_client: 'Dispatched to UI',
  ui_confirmed: 'UI State Confirmed',
  no_op_satisfied: 'Already Satisfied',
};

const PARSER_LABELS: Record<string, string> = {
  deterministic_fast_path: 'Fast Path',
  gemini: 'Gemini AI',
  deterministic_fallback: 'Rule Fallback',
};

function formatAmount(minor: unknown, currency = 'INR'): string {
  const num = typeof minor === 'number' ? minor : 0;
  return `${currency} ${(num / 100).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
}

function formatEventDetail(detail: Record<string, unknown>): string {
  const entries = Object.entries(detail).filter(([, v]) => v !== null && v !== undefined);
  if (entries.length === 0) return 'Completed';
  return entries
    .map(([k, v]) => {
      const label = k.replace(/_/g, ' ');
      if (Array.isArray(v)) return `${label}: ${v.length ? v.join(', ') : 'none'}`;
      if (typeof v === 'object') return `${label}: ${JSON.stringify(v)}`;
      return `${label}: ${String(v)}`;
    })
    .join(' · ');
}

export function IntentCanvas({
  role,
  productionMode,
  contextTx,
  detailOpen,
  currentRoute,
  initialRun,
  initialEvents,
  dispatchHandlers,
  onClearContextTx,
  onWriteCompleted,
}: IntentCanvasProps) {
  const [goalText, setGoalText] = useState(
    contextTx ? 'Find why this payment failed.' : EXAMPLE_INTENTS[0],
  );
  const [intent, setIntent] = useState<StructuredIntent | null>(initialRun?.intent ?? null);
  const [run, setRun] = useState<RunRecord | null>(initialRun ?? null);
  const [events, setEvents] = useState<RunEvent[]>(initialEvents ?? []);
  const [products, setProducts] = useState<Product[]>([]);
  const [selectedProductIds, setSelectedProductIds] = useState<string[]>([]);
  const [simulateFault, setSimulateFault] = useState(false);
  const [busy, setBusy] = useState<'idle' | 'working'>('idle');
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (contextTx) {
      setGoalText('Find why this payment failed.');
    }
  }, [contextTx]);

  useEffect(() => {
    if (initialRun) {
      setIntent(initialRun.intent);
      setRun(initialRun);
      setEvents(initialEvents ?? []);
    }
  }, [initialRun, initialEvents]);

  function buildContext(productIdsOverride?: string[]): IntentContext {
    if (contextTx) {
      return {
        current_view: detailOpen ? 'transaction_detail' : 'transactions',
        transaction_id: contextTx.id,
        transaction_reference: contextTx.reference,
        loaded_transactions: true,
        product_ids: productIdsOverride ?? selectedProductIds,
      };
    }
    return {
      current_view: 'overview',
      loaded_transactions: false,
      product_ids: productIdsOverride ?? selectedProductIds,
    };
  }

  async function runGoalSubmission(productIdsOverride?: string[]) {
    if (busy !== 'idle' || !goalText.trim()) return;
    setBusy('working');
    setError(null);
    setRun(null);
    setEvents([]);
    const ctx = buildContext(productIdsOverride);

    try {
      const interpreted = await api.interpretIntent(undefined, goalText, ctx);
      setIntent(interpreted);

      if (interpreted.clarification_needed && interpreted.clarification_type === 'select_products' && products.length === 0) {
        const res = await api.listProducts();
        setProducts(res.items);
      }

      const planned = await api.planRun(
        undefined,
        interpreted,
        ctx,
        true,
        !productionMode && simulateFault,
      );
      setRun(planned.run);
      setEvents(planned.events);

      const uiActions = (planned.run.result?.ui_actions || []) as UiActionCommand[];
      const fetchedTx = (planned.run.result?.transaction || null) as Transaction | null;
      const relatedTicket = planned.run.result?.related_ticket as Record<string, unknown> | null | undefined;
      const comparison = planned.run.result?.comparison as { products?: Product[] } | undefined;
      const report = (planned.run.result?.report || null) as MonthlyReport | null;

      if (uiActions.length > 0) {
        const mergedTx: Transaction | null = fetchedTx
          ? {
              ...fetchedTx,
              ticket_id: (relatedTicket?.id as string | undefined) ?? fetchedTx.ticket_id ?? null,
              ticket_status: (relatedTicket?.status as string | undefined) ?? fetchedTx.ticket_status ?? null,
              ticket_summary: (relatedTicket?.summary as string | undefined) ?? fetchedTx.ticket_summary ?? null,
            }
          : null;
        const outcome = dispatchUiActions(
          uiActions,
          { fetchedTx: mergedTx, comparedProducts: comparison?.products, report },
          currentRoute,
          contextTx?.id ?? null,
          detailOpen,
          dispatchHandlers,
        );
        if (outcome.confirmedActions.length > 0) {
          await api.acknowledgeUiActions(planned.run.id, {
            confirmed_actions: outcome.confirmedActions,
            route: outcome.finalRoute,
            selected_transaction_id: outcome.selectedTransactionId,
            detail_open: outcome.detailOpen,
          });
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to process request.');
    } finally {
      setBusy('idle');
    }
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    void runGoalSubmission();
  }

  function toggleProduct(id: string) {
    setSelectedProductIds((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id);
      if (prev.length >= 3) return [...prev.slice(1), id];
      return [...prev, id];
    });
  }

  async function handleApproveAndExecute() {
    if (!run || busy !== 'idle') return;
    setBusy('working');
    setError(null);
    try {
      const res = await api.approveAndExecuteRun(undefined, run.id, !productionMode && simulateFault);
      setRun(res.run);
      setEvents(res.events);
      if (res.run.status === 'completed') {
        await onWriteCompleted();
        const uiActions = (res.run.result?.ui_actions || []) as UiActionCommand[];
        if (uiActions.length > 0) {
          const outcome = dispatchUiActions(
            uiActions,
            {},
            currentRoute,
            contextTx?.id ?? null,
            detailOpen,
            dispatchHandlers,
          );
          if (outcome.confirmedActions.length > 0) {
            await api.acknowledgeUiActions(res.run.id, {
              confirmed_actions: outcome.confirmedActions,
              route: outcome.finalRoute,
              selected_transaction_id: outcome.selectedTransactionId,
              detail_open: outcome.detailOpen,
            });
          }
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Approval and execution failed.');
    } finally {
      setBusy('idle');
    }
  }

  async function handleRetry() {
    if (!run || busy !== 'idle') return;
    setBusy('working');
    setError(null);
    try {
      const res = await api.executeRun(undefined, run.id, false);
      setRun(res.run);
      setEvents(res.events);
      if (res.run.status === 'completed') {
        await onWriteCompleted();
        const uiActions = (res.run.result?.ui_actions || []) as UiActionCommand[];
        if (uiActions.length > 0) {
          const outcome = dispatchUiActions(
            uiActions,
            {},
            currentRoute,
            contextTx?.id ?? null,
            detailOpen,
            dispatchHandlers,
          );
          if (outcome.confirmedActions.length > 0) {
            await api.acknowledgeUiActions(res.run.id, {
              confirmed_actions: outcome.confirmedActions,
              route: outcome.finalRoute,
              selected_transaction_id: outcome.selectedTransactionId,
              detail_open: outcome.detailOpen,
            });
          }
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Retry failed.');
    } finally {
      setBusy('idle');
    }
  }

  const proposedTargets = run?.plan.proposed_targets ?? [];
  const excludedSummary = run?.plan.excluded_summary;
  const needsApproval = Boolean(run && run.plan.requires_approval && run.status === 'planned');

  return (
    <div className="canvas-stack">
      <section className="panel compact-panel">
        <div className="panel-head">
          <div>
            <p className="eyebrow">INTENT STUDIO</p>
            <h2>What would you like to do?</h2>
          </div>
          <span className={`badge role-${role}`}>{role}</span>
        </div>

        {contextTx && (
          <div className="context-pill-bar">
            <span>
              Selected payment: <strong className="mono">{contextTx.reference}</strong> ({contextTx.customer_label})
            </span>
            <button type="button" className="btn-link" onClick={onClearContextTx}>
              Clear selection
            </button>
          </div>
        )}

        <form onSubmit={handleSubmit} className="intent-bar">
          <input
            type="text"
            className="input intent-input"
            value={goalText}
            onChange={(e) => setGoalText(e.target.value)}
            placeholder="Describe a payment operations, reporting, or product comparison goal…"
            aria-label="Business goal"
          />
          <button type="submit" className="btn-primary" disabled={busy !== 'idle' || !goalText.trim()}>
            {busy === 'working' ? 'Working…' : 'Run Goal'}
          </button>
        </form>

        <div className="chip-row">
          {EXAMPLE_INTENTS.map((ex) => (
            <button key={ex} type="button" className="chip" onClick={() => setGoalText(ex)}>
              {ex}
            </button>
          ))}
        </div>

        {!productionMode && (
          <details className="dev-controls">
            <summary>Developer Testing Controls</summary>
            <label className="fault-toggle">
              <input
                type="checkbox"
                checked={simulateFault}
                onChange={(e) => setSimulateFault(e.target.checked)}
              />
              <span>Simulate transient read timeout on next execution (tests safe retry)</span>
            </label>
          </details>
        )}

        {error && (
          <div className="alert-banner danger" role="alert">
            {error}
          </div>
        )}
      </section>

      {intent && intent.clarification_needed && intent.clarification_type === 'select_products' && (
        <section className="panel compact-panel">
          <div className="panel-head">
            <div>
              <p className="eyebrow">SELECT 3 PRODUCTS TO COMPARE</p>
              <h3>Workspace Product Catalogue</h3>
            </div>
            <span className="badge neutral">{selectedProductIds.length} / 3 selected</span>
          </div>
          <div className="product-picker-grid">
            {products.map((p) => {
              const checked = selectedProductIds.includes(p.id);
              return (
                <button
                  key={p.id}
                  type="button"
                  className={checked ? 'demo-user-btn selected-card' : 'demo-user-btn'}
                  onClick={() => toggleProduct(p.id)}
                >
                  <div className="demo-user-top">
                    <strong>{p.name}</strong>
                    <span className="badge neutral">{p.category}</span>
                  </div>
                  <span className="mono-sub">
                    {formatAmount(p.monthly_price_minor, p.currency)}/mo · {p.settlement_sla_hours}h SLA ·{' '}
                    {p.transaction_fee_bps} bps
                  </span>
                </button>
              );
            })}
          </div>
          <div className="action-bar">
            <button
              type="button"
              className="btn-primary"
              disabled={selectedProductIds.length !== 3 || busy !== 'idle'}
              onClick={() => void runGoalSubmission(selectedProductIds)}
            >
              Compare Selected 3 Products
            </button>
          </div>
        </section>
      )}

      {intent && run && !(intent.clarification_needed && intent.clarification_type === 'select_products') && (
        <>
          <section className="panel compact-panel">
            <div className="panel-head">
              <div>
                <p className="eyebrow">WORKFLOW SUMMARY</p>
                <h3>{OBJECTIVE_TITLES[intent.objective] || intent.objective}</h3>
              </div>
              <div className="badge-row">
                <span className="badge neutral">{PARSER_LABELS[intent.parser_source] || intent.parser_source}</span>
                <span className={`badge status-${run.status}`}>{STATUS_LABELS[run.status] || run.status}</span>
              </div>
            </div>

            {intent.clarification_needed && (
              <div className="alert-banner gate">{intent.clarification_question}</div>
            )}
            {run.plan.reason && run.status !== 'completed' && (
              <div className="alert-banner danger">{run.plan.reason}</div>
            )}
            {run.status === 'failed' && (
              <div className="alert-banner danger">
                {String(run.result?.error || 'Execution encountered a transient error.')}
                {Boolean(run.result?.retry_allowed) && (
                  <div className="action-bar">
                    <button type="button" className="btn-gate" onClick={handleRetry} disabled={busy !== 'idle'}>
                      Retry Safely
                    </button>
                  </div>
                )}
              </div>
            )}

            {needsApproval && (
              <div className="approval-box">
                <div>
                  <strong>Approval Required — Exact Proposed Scope ({proposedTargets.length} records)</strong>
                  <p className="muted-sub">
                    {excludedSummary?.already_have_ticket
                      ? `${excludedSummary.already_have_ticket} failed payment(s) in range already have tickets and are excluded.`
                      : 'Support tickets will be created strictly for the listed failed payments below.'}
                  </p>
                </div>

                <div className="table-wrap" style={{ marginTop: 12 }}>
                  <table>
                    <thead>
                      <tr>
                        <th>Payment Ref</th>
                        <th>Merchant</th>
                        <th>Amount</th>
                        <th>Failure Reason</th>
                      </tr>
                    </thead>
                    <tbody>
                      {proposedTargets.map((t) => (
                        <tr key={t.id}>
                          <td className="mono">{t.reference}</td>
                          <td>{t.customer_label}</td>
                          <td className="mono">{formatAmount(t.amount_minor, t.currency)}</td>
                          <td className="mono muted">{t.failure_code || '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="action-bar">
                  <button
                    type="button"
                    className="btn-gate"
                    onClick={handleApproveAndExecute}
                    disabled={busy !== 'idle'}
                  >
                    {busy === 'working'
                      ? 'Approving & Creating Tickets…'
                      : `Approve & Create ${proposedTargets.length} Ticket(s)`}
                  </button>
                </div>
              </div>
            )}

            {run.status === 'completed' && <ResultPanel result={run.result || {}} />}
          </section>

          <details className="panel compact-panel inspector-details">
            <summary className="inspector-summary">
              Execution Inspector · {run.plan.steps.length} planned step(s) · Cost {run.plan.total_cost}
              {intent.model_id ? ` · ${intent.model_id}` : ''}
            </summary>

            <div className="inspector-body">
              <p className="muted-sub">
                Initial context facts: <code className="mono">{run.plan.initial_facts.join(', ') || 'none'}</code> →
                Goal: <code className="mono">{run.plan.goal_facts.join(', ') || 'none'}</code>
              </p>

              <ol className="plan-steps-list">
                {run.plan.steps.map((step, idx) => (
                  <li key={step.name} className="plan-step-card">
                    <div className="plan-step-top">
                      <strong>
                        {idx + 1}. {step.label}
                      </strong>
                      <span className="badge neutral">cost {step.cost}</span>
                    </div>
                    <p className="muted-sub">Verification: {step.verification}</p>
                  </li>
                ))}
              </ol>

              {events.length > 0 && (
                <>
                  <h4 style={{ marginTop: 16, marginBottom: 8 }}>Audit Timeline</h4>
                  <ul className="event-timeline">
                    {events.map((ev) => (
                      <li key={ev.id}>
                        <span className="mono">{ev.action}</span>
                        <span className={`badge status-${ev.status}`}>{STATUS_LABELS[ev.status] || ev.status}</span>
                        <span className="muted-sub">{formatEventDetail(ev.detail)}</span>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </div>
          </details>
        </>
      )}
    </div>
  );
}

function ResultPanel({ result }: { result: Record<string, unknown> }) {
  const objective = String(result.objective || '');

  if (objective === 'investigate_payment') {
    const tx = (result.transaction || {}) as Record<string, unknown>;
    const ticket = result.related_ticket as Record<string, unknown> | null | undefined;
    return (
      <div className="result-block">
        <dl className="kv-list two-col">
          <div>
            <dt>Payment Reference</dt>
            <dd className="mono">{String(tx.reference || '—')}</dd>
          </div>
          <div>
            <dt>Merchant</dt>
            <dd>{String(tx.customer_label || '—')}</dd>
          </div>
          <div>
            <dt>Amount</dt>
            <dd className="mono">{formatAmount(tx.amount_minor, String(tx.currency || 'INR'))}</dd>
          </div>
          <div>
            <dt>Status &amp; Failure Code</dt>
            <dd className="mono">
              {String(tx.status || '—')} · {String(tx.failure_code || 'none')}
            </dd>
          </div>
          <div>
            <dt>Failure Detail</dt>
            <dd>{String(tx.failure_detail || 'No failure reported.')}</dd>
          </div>
          <div>
            <dt>Support Ticket</dt>
            <dd>{ticket ? `${String(ticket.status)} — ${String(ticket.summary)}` : 'No ticket opened yet'}</dd>
          </div>
        </dl>
      </div>
    );
  }

  if (objective === 'triage_failed_payments') {
    const created = (result.created_tickets || []) as Record<string, unknown>[];
    const verifiedIds = (result.verified_ticket_ids || []) as string[];
    const message = result.message ? String(result.message) : null;
    if (message && created.length === 0) {
      return <div className="alert-banner success">{message}</div>;
    }
    return (
      <div className="result-block">
        <p className="muted-copy">
          Created and independently verified <strong>{verifiedIds.length}</strong> support ticket(s).
        </p>
        {created.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Payment Ref</th>
                  <th>Failure Code</th>
                  <th>Summary</th>
                  <th>Ticket Status</th>
                </tr>
              </thead>
              <tbody>
                {created.map((tk) => (
                  <tr key={String(tk.id)}>
                    <td className="mono">{String(tk.transaction_reference || '—')}</td>
                    <td className="mono muted">{String(tk.failure_code || '—')}</td>
                    <td>{String(tk.summary || '')}</td>
                    <td>
                      <span className="badge status-open">{String(tk.status || 'open')}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    );
  }

  if (objective === 'monthly_report') {
    const report = (result.report || {}) as Record<string, unknown>;
    const statusBreakdown = (report.status_breakdown || {}) as Record<string, number>;
    const failureCodes = (report.failure_codes || {}) as Record<string, number>;
    const days = Number(report.time_range_days || 30);
    return (
      <div className="result-block">
        <div className="panel-head">
          <dl className="kv-list two-col">
            <div>
              <dt>Transactions ({days}d)</dt>
              <dd className="mono">{String(report.total_transactions ?? 0)}</dd>
            </div>
            <div>
              <dt>Total Volume / Failed Volume</dt>
              <dd className="mono">
                {formatAmount(report.total_amount_minor, String(report.currency || 'INR'))} /{' '}
                {formatAmount(report.failed_amount_minor, String(report.currency || 'INR'))}
              </dd>
            </div>
          </dl>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => void api.downloadMonthlyCsv(days)}
          >
            Download CSV Report
          </button>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Metric</th>
                <th>Category</th>
                <th>Count</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(statusBreakdown).map(([k, v]) => (
                <tr key={`st-${k}`}>
                  <td>Payment Status</td>
                  <td className="mono">{k}</td>
                  <td className="mono">{v}</td>
                </tr>
              ))}
              {Object.entries(failureCodes).map(([k, v]) => (
                <tr key={`fc-${k}`}>
                  <td>Failure Reason</td>
                  <td className="mono">{k}</td>
                  <td className="mono">{v}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  }

  if (objective === 'compare_products') {
    const comparison = (result.comparison || {}) as Record<string, unknown>;
    const items = (comparison.products || []) as Product[];
    const highlights = (comparison.highlights || {}) as Record<string, string>;
    return (
      <div className="result-block">
        <div className="chip-row" style={{ marginBottom: 12 }}>
          <span className="badge status-completed">Lowest Price: {highlights.lowest_monthly_price}</span>
          <span className="badge status-completed">Fastest SLA: {highlights.fastest_settlement_sla}</span>
          <span className="badge status-completed">Lowest Fee: {highlights.lowest_transaction_fee}</span>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Product</th>
                <th>Category</th>
                <th>Monthly Price</th>
                <th>Settlement SLA</th>
                <th>Fee (bps)</th>
                <th>Supported Rails</th>
                <th>Fraud Shield</th>
              </tr>
            </thead>
            <tbody>
              {items.map((p) => (
                <tr key={p.id}>
                  <td>
                    <strong>{p.name}</strong>
                    <div className="mono-sub">{p.sku}</div>
                  </td>
                  <td>{p.category}</td>
                  <td className="mono">{formatAmount(p.monthly_price_minor, p.currency)}</td>
                  <td className="mono">{p.settlement_sla_hours}h</td>
                  <td className="mono">{p.transaction_fee_bps} bps</td>
                  <td>{p.supported_rails}</td>
                  <td>{p.fraud_shield_included ? 'Included' : 'Optional'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  }

  return <p className="muted-copy">Workflow completed.</p>;
}
