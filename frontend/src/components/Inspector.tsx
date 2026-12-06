import { useEffect, useState } from 'react';
import { CheckCircle2, ChevronDown, Clock, ShieldAlert, SkipForward, X, XCircle } from 'lucide-react';

import {
  eventStatusLabel,
  eventTone,
  humanFailureReason,
  objectiveTitle,
  runLabel,
  runTone,
} from '../lib/status';
import type { IntentContext, MonthlyReport, RunEvent, RunRecord, StructuredIntent, Ticket, Transaction } from '../types';

export type RunLifecycle =
  | 'idle'
  | 'interpreting'
  | 'planning'
  | 'clarification'
  | 'awaiting_approval'
  | 'executing'
  | 'verified'
  | 'already_satisfied'
  | 'not_found'
  | 'blocked'
  | 'failed'
  | 'cancelled';

interface InspectorProps {
  lifecycle?: RunLifecycle;
  run: RunRecord | null;
  events: RunEvent[];
  interpreted: StructuredIntent | null;
  originContext: IntentContext | null;
  clarification: { question: string; type?: string | null } | null;
  open: boolean;
  busy: boolean;
  canWrite: boolean;
  currentPayment?: Transaction | null;
  currentTicket?: Ticket | null;
  onToggle: () => void;
  onDismiss: () => void;
  onRunSuggestedIntent: (prompt: string) => void;
  onApprove: () => void;
  onRetry: () => void;
  onCancel: () => void;
  onOpenActivity: () => void;
}

type NodeVisualState =
  | 'completed'
  | 'running'
  | 'awaiting_approval'
  | 'failed'
  | 'blocked'
  | 'skipped'
  | 'planned';

function inferServiceDestination(stepName: string): string {
  const s = stepName.toLowerCase();
  if (s.includes('ticket') || s.includes('support')) return 'Support';
  if (s.includes('product') || s.includes('comparison')) return 'Products';
  if (s.includes('report')) return 'Reports';
  if (s.includes('activity') || s.includes('history')) return 'Activity';
  if (s.includes('transaction') || s.includes('payment') || s.includes('failures')) return 'Payments';
  return 'IntentOS Engine';
}

function nodeStateForStep(
  stepName: string,
  requiresApproval: boolean,
  run: RunRecord | null,
  events: RunEvent[],
  lifecycle?: RunLifecycle,
): { state: NodeVisualState; label: string; event: RunEvent | null } {
  const stepEvents = events.filter((e) => e.action === stepName);
  const last = stepEvents[stepEvents.length - 1] || null;
  if (last?.status === 'server_verified' || last?.status === 'ui_confirmed') {
    return { state: 'completed', label: 'Completed', event: last };
  }
  if (last?.status === 'failed') {
    return { state: 'failed', label: 'Failed', event: last };
  }
  if (last?.status === 'blocked') {
    return { state: 'blocked', label: 'Blocked', event: last };
  }
  if (run?.status === 'blocked') {
    return { state: 'blocked', label: 'Blocked', event: last };
  }
  if (last?.status === 'dispatched_to_client') {
    return lifecycle === 'executing'
      ? { state: 'running', label: 'Verifying destination', event: last }
      : { state: 'planned', label: 'UI unverified', event: last };
  }
  if (run?.status === 'planned' && requiresApproval) {
    return { state: 'awaiting_approval', label: 'Awaiting approval', event: last };
  }
  if (run?.status === 'failed') {
    return { state: 'planned', label: 'Not verified', event: last };
  }
  return { state: 'planned', label: 'Planned', event: last };
}

function NodeIcon({ state }: { state: NodeVisualState }) {
  if (state === 'completed') return <CheckCircle2 size={14} aria-hidden="true" />;
  if (state === 'failed' || state === 'blocked') return <XCircle size={14} aria-hidden="true" />;
  if (state === 'awaiting_approval') return <ShieldAlert size={14} aria-hidden="true" />;
  if (state === 'skipped') return <SkipForward size={14} aria-hidden="true" />;
  if (state === 'running') return <Clock size={14} className="spin-slow" aria-hidden="true" />;
  return <Clock size={14} aria-hidden="true" />;
}

export function Inspector({
  lifecycle = 'idle',
  run,
  events,
  interpreted,
  originContext,
  clarification,
  open,
  busy,
  canWrite,
  currentPayment,
  currentTicket,
  onToggle,
  onDismiss,
  onRunSuggestedIntent,
  onApprove,
  onRetry,
  onCancel,
  onOpenActivity,
}: InspectorProps) {
  const [scopePage, setScopePage] = useState(0);
  const [showAllTargets, setShowAllTargets] = useState(false);

  useEffect(() => {
    setScopePage(0);
    setShowAllTargets(false);
  }, [run?.id]);

  const inProgress = lifecycle === 'interpreting' || lifecycle === 'planning' || lifecycle === 'executing';
  if (!run && !clarification && !inProgress && lifecycle !== 'not_found' && lifecycle !== 'blocked') {
    return null;
  }

  if (!clarification && inProgress && !(open && run?.status === 'completed')) {
    const message = lifecycle === 'interpreting'
      ? 'Interpreting objective'
      : lifecycle === 'planning'
        ? 'Planning workflow'
        : run?.status === 'completed'
          ? 'Verifying workspace destination'
          : 'Executing approved workflow';
    return (
      <section className="inspector inspector-in-progress collapsed" role="status">
        <i className="workflow-progress-line" aria-hidden="true" />
        <div className="inspector-head">
          <div className="receipt-lead">
            <span className="eyebrow">Workflow</span>
            <strong>{message}…</strong>
          </div>
        </div>
      </section>
    );
  }

  const checkingDestination = lifecycle === 'executing' && run?.status === 'completed';
  const destinationFailed = lifecycle === 'failed' && run?.status === 'completed';
  const tone = checkingDestination ? 'iris' : destinationFailed ? 'rose' : run ? runTone(run.status) : lifecycle === 'blocked' ? 'rose' : 'amber';
  const label = checkingDestination ? 'Verifying destination' : destinationFailed ? 'UI unverified' : run ? runLabel(run) : lifecycle === 'blocked' ? 'Unsupported' : 'Clarification required';
  const title = run
    ? objectiveTitle(run.intent.objective)
    : interpreted?.objective === 'unsupported'
      ? 'Unsupported request'
      : 'Clarification needed';

  const steps = run?.plan?.steps || [];
  const eliminated = run?.plan?.eliminated_steps || [];
  const contextSkipped = eliminated.filter((e) => e.reason.startsWith('Skipped by Dijkstra'));
  const perm = run?.plan?.permission_decision;
  const targets = run?.plan?.proposed_targets || [];
  const resolutionTarget = run?.plan?.target_ticket;
  const approvalTargetCount = resolutionTarget ? 1 : targets.length;
  const optimization = run?.plan?.optimization;
  const excluded = run?.plan?.excluded_summary;
  const serverEvents = events.filter((e) => e.status === 'server_verified');
  const uiEvents = events.filter((e) => e.status === 'ui_confirmed');
  const retryAllowed = Boolean(run?.status === 'failed' && run?.result?.retry_allowed);
  const isApprovalPending = Boolean(run && run.status === 'planned' && run.plan.requires_approval);

  const txResult = (run?.result?.transaction || null) as Transaction | null;
  const relatedTicket = (run?.result?.related_ticket || null) as Ticket | null;
  const reportResult = (run?.result?.report || null) as MonthlyReport | null;
  const createdTickets = (run?.result?.created_tickets || []) as Ticket[];
  const skippedDupes = (run?.result?.skipped_duplicates || []) as unknown[];
  const txsList = (run?.result?.transactions || []) as Transaction[];
  const comparisonObj = (run?.result?.comparison || null) as { products?: unknown[] } | null;
  const activityTotal = typeof run?.result?.activity_total === 'number' ? run.result.activity_total : null;

  const outcomeMsg =
    (typeof run?.result?.message === 'string' && run.result.message) ||
    (typeof run?.result?.error === 'string' && run.result.error) ||
    run?.plan?.reason ||
    interpreted?.unsupported_reason ||
    null;

  const matchSummary = (noun: string, shown: number, total: unknown) => {
    if (typeof total !== 'number') return `${shown} ${noun}${shown === 1 ? '' : 's'} shown`;
    const matches = `${total.toLocaleString('en-IN')} matching ${noun}${total === 1 ? '' : 's'}`;
    return total > shown ? `${matches} (${shown} in this result)` : matches;
  };

  // Derive the receipt from the actual execution state.
  let receiptHeadline = title;
  let receiptDetail = outcomeMsg || '';

  if (clarification) {
    receiptHeadline = 'Clarification required';
    receiptDetail = clarification.question;
  } else if (checkingDestination) {
    receiptHeadline = 'Verifying workspace destination';
    receiptDetail = '';
  } else if (destinationFailed) {
    receiptHeadline = 'Workspace verification incomplete';
    receiptDetail = 'Review the verified server actions and the destination status.';
  } else if (run?.status === 'completed') {
    const obj = run.intent.objective;
    if (obj === 'investigate_payment' && txResult) {
      receiptHeadline = 'Payment located';
      receiptDetail = `${txResult.failure_code ? humanFailureReason(txResult.failure_code) : txResult.status} · ${txResult.reference}${relatedTicket ? ` · Ticket ${relatedTicket.status}` : ''}`;
    } else if (obj === 'open_linked_ticket') {
      if (relatedTicket) {
        receiptHeadline = `Ticket linked (${relatedTicket.status})`;
        receiptDetail = `${relatedTicket.summary} · ${txResult?.reference || run.intent.transaction_reference || ''}`;
      } else {
        receiptHeadline = 'Missing linked ticket';
        receiptDetail = outcomeMsg || `No ticket exists yet for ${txResult?.reference || run.intent.transaction_reference || 'this payment'}.`;
      }
    } else if (obj === 'filter_payments') {
      receiptHeadline = 'Payments filtered';
      receiptDetail = matchSummary('transaction', txsList.length, run.result?.transactions_total);
    } else if (obj === 'compare_products' && comparisonObj?.products) {
      receiptHeadline = 'Comparison ready';
      receiptDetail = `${comparisonObj.products.length} products compared side by side`;
    } else if (obj === 'monthly_report' && reportResult) {
      receiptHeadline = 'Report ready';
      receiptDetail = `${reportResult.period_label} · ${reportResult.total_transactions.toLocaleString('en-IN')} transactions`;
    } else if (obj === 'triage_failed_payments') {
      if (run.plan.status === 'no_op_satisfied') {
        receiptHeadline = 'No new tickets required';
        receiptDetail = outcomeMsg || 'All failed payments in range already have tickets.';
      } else {
        receiptHeadline = 'Tickets created & verified';
        receiptDetail = `${createdTickets.length} created${skippedDupes.length > 0 ? ` · ${skippedDupes.length} skipped` : ''}`;
      }
    } else if (obj === 'resolve_ticket') {
      receiptHeadline = run.plan.status === 'no_op_satisfied' ? 'Already resolved' : 'Ticket resolved & verified';
      receiptDetail = outcomeMsg || 'Support ticket status updated to resolved.';
    } else if (obj === 'list_tickets') {
      const tkItems = (run?.result?.tickets || []) as Ticket[];
      receiptHeadline = 'Support queue updated';
      receiptDetail = matchSummary('ticket', tkItems.length, run.result?.tickets_total);
    } else if (obj === 'query_activity') {
      receiptHeadline = 'Activity filtered';
      receiptDetail = `${activityTotal ?? ((run?.result?.activity_runs as unknown[] | undefined)?.length ?? 0)} authorized workflow run(s)`;
    }
  } else if (isApprovalPending) {
    receiptHeadline = 'Approval required';
    receiptDetail = `Review ${approvalTargetCount} proposed target record${approvalTargetCount === 1 ? '' : 's'} before execution.`;
  } else if (run?.status === 'failed') {
    receiptHeadline = retryAllowed ? 'Recoverable interruption' : 'Workflow failed';
    receiptDetail = outcomeMsg || 'Execution or verification did not complete cleanly.';
  } else if (run?.status === 'blocked') {
    receiptHeadline = 'Permission denied';
    receiptDetail = outcomeMsg || 'Action blocked by workspace authorization.';
  } else if (run?.status === 'cancelled') {
    receiptHeadline = 'Approval cancelled';
    receiptDetail = 'No writes were executed.';
  }

  // Context-aware, permission-checked next actions (never auto-executed, never shown to viewers for writes)
  const suggestionPayment = currentPayment && currentPayment.id === txResult?.id ? currentPayment : txResult;
  const suggestionTicket = currentTicket && currentTicket.id === relatedTicket?.id ? currentTicket : relatedTicket;
  const nextActions: { label: string; prompt: string }[] = [];
  if (run?.status === 'completed' && !clarification && !destinationFailed && !checkingDestination) {
    if (run.intent.objective === 'investigate_payment' && suggestionPayment) {
      const ticketStatus = suggestionPayment.ticket_status ?? suggestionTicket?.status;
      if (suggestionPayment.ticket_id || suggestionTicket) {
        nextActions.push({
          label: ticketStatus ? 'Open linked ticket (' + ticketStatus + ')' : 'Open linked ticket',
          prompt: `Open the ticket linked to ${suggestionPayment.reference}.`,
        });
      } else if (suggestionPayment.status === 'failed' && canWrite) {
        nextActions.push({
          label: `Create ticket for ${suggestionPayment.reference}`,
          prompt: `Create a support ticket for ${suggestionPayment.reference}.`,
        });
      }
      if (suggestionPayment.failure_code) {
        nextActions.push({
          label: `Find ${humanFailureReason(suggestionPayment.failure_code).toLowerCase()} failures`,
          prompt: `Show failed payments with ${humanFailureReason(suggestionPayment.failure_code).toLowerCase()}.`,
        });
      }
    } else if (run.intent.objective === 'open_linked_ticket' && suggestionTicket?.status === 'open' && canWrite) {
      nextActions.push({ label: 'Resolve this ticket', prompt: 'Resolve ticket ' + suggestionTicket.id + '.' });
    } else if (run.intent.objective === 'open_linked_ticket' && !suggestionTicket && suggestionPayment?.status === 'failed' && canWrite) {
      nextActions.push({
        label: `Create ticket for ${suggestionPayment.reference}`,
        prompt: `Create a support ticket for ${suggestionPayment.reference}.`,
      });
    } else if (run.intent.objective === 'monthly_report') {
      nextActions.push({
        label: 'Show failed payments',
        prompt: 'Show failed payments.',
      });
    } else if (run.intent.objective === 'triage_failed_payments' && createdTickets.length > 0) {
      nextActions.push({
        label: 'Show open support tickets',
        prompt: 'Show open support tickets.',
      });
    }
  }

  const pageSize = 10;
  const totalScopePages = Math.max(1, Math.ceil(targets.length / pageSize));
  const visibleTargets = showAllTargets
    ? targets
    : targets.slice(scopePage * pageSize, (scopePage + 1) * pageSize);

  const ctxLabel = originContext
    ? [
        originContext.current_view,
        originContext.transaction_reference || null,
        originContext.product_ids?.length ? `${originContext.product_ids.length} products` : null,
      ]
        .filter(Boolean)
        .join(' · ')
    : 'overview';

  const verifiedActions = new Set([...serverEvents, ...uiEvents].map((event) => event.action)).size;
  const skippedLabel = contextSkipped.length > 0 ? ' · ' + contextSkipped.length + ' skipped by context' : '';
  const actionCountMetric = run?.status === 'completed'
    ? verifiedActions + ' verified action' + (verifiedActions === 1 ? '' : 's') + skippedLabel
    : run
      ? steps.length + ' planned step' + (steps.length === 1 ? '' : 's') + skippedLabel
      : null;

  const availableMatchedCount = Number((interpreted?.filters as Record<string, unknown> | undefined)?.available_count || 0);
  const canCompareAvailable =
    Boolean(clarification && clarification.type === 'select_products' && (interpreted?.product_ids?.length || 0) >= 2);

  return (
    <section
      className={`inspector ${open || isApprovalPending || retryAllowed || Boolean(clarification) ? '' : 'collapsed'}`}
      aria-live="polite"
    >
      {/* Level 1: Compact Outcome Receipt */}
      <div className="inspector-head workflow-receipt">
        <div className="receipt-lead">
          <span className="eyebrow">Workflow</span>
          <strong>{receiptHeadline}</strong>
          {receiptDetail && <span className="receipt-detail">{receiptDetail}</span>}
          {actionCountMetric && (
            <span className="muted mono" style={{ fontSize: 11 }}>
              {actionCountMetric}
            </span>
          )}
        </div>
        <div className="inspector-actions">
          <span className={`pill ${tone}`}>{label}</span>
          {run && (
            <button className="quiet" onClick={onToggle} type="button">
              {open ? 'Hide details' : 'View workflow'}
            </button>
          )}
          {run && (
            <button className="quiet" onClick={onOpenActivity} type="button">
              View audit history
            </button>
          )}
          {!isApprovalPending && !busy && (
            <button
              className="quiet"
              onClick={onDismiss}
              type="button"
              aria-label="Dismiss workflow"
              data-tooltip="Dismiss workflow"
            >
              <X size={14} />
            </button>
          )}
        </div>
      </div>

      {nextActions.length > 0 && !isApprovalPending && (
        <div className="receipt-next-actions" aria-label="Contextual next actions">
          <span className="eyebrow">Next</span>
          {nextActions.map((act) => (
            <button
              key={act.label}
              type="button"
              className="context-chip"
              disabled={busy}
              onClick={() => onRunSuggestedIntent(act.prompt)}
            >
              {act.label}
            </button>
          ))}
        </div>
      )}

      {/* Exact-scope approval gate */}
      {isApprovalPending && run && (
        <div className="metric inspector-callout approval" data-testid="approval-gate-panel" style={{ marginTop: 10 }}>
          <div className="inspector-head">
            <div>
              <p className="eyebrow">Exact-scope approval required</p>
              <b>
                {resolutionTarget ? 'Resolve 1 support ticket' : 'Create ' + targets.length + ' support ticket' + (targets.length === 1 ? '' : 's')}
                {!resolutionTarget && run.intent.time_range_days ? ` (last ${run.intent.time_range_days} days window)` : ''}
              </b>
            </div>
            {!resolutionTarget && typeof excluded?.total_failed_in_range === 'number' && (
              <span className="muted" style={{ fontSize: 13 }}>
                {(excluded.total_failed_in_range ?? 0) >= 200 ? 'Failed in examined batch' : 'Failed in range'}: {excluded.total_failed_in_range ?? targets.length} · Already ticketed (excluded):{' '}
                {excluded.already_have_ticket ?? 0} · Eligible: {excluded.eligible_without_ticket ?? targets.length}
              </span>
            )}
          </div>

          {resolutionTarget && (
            <dl className="approval-scope" aria-label="Ticket resolution scope">
              <div><dt>Ticket</dt><dd>{resolutionTarget.id}</dd></div>
              <div><dt>Linked payment</dt><dd>{resolutionTarget.transaction_reference || 'No reference available'}</dd></div>
              <div><dt>Status change</dt><dd>{resolutionTarget.status} → resolved</dd></div>
            </dl>
          )}
          <p className="muted approval-safeguard">
            Approval covers only the records shown. IntentOS checks your write permission and verifies the result.
          </p>

          {targets.length > 0 && (
            <>
              <div className="table" style={{ marginTop: 8, maxHeight: 280, overflowY: 'auto' }}>
                <table>
                  <thead>
                    <tr>
                      <th>Reference</th>
                      <th>Merchant</th>
                      <th>Amount</th>
                      <th>Failure reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visibleTargets.map((t) => (
                      <tr key={t.id}>
                        <td className="mono">{t.reference}</td>
                        <td>{t.customer_label}</td>
                        <td className="mono">₹{(t.amount_minor / 100).toLocaleString('en-IN')}</td>
                        <td>{humanFailureReason(t.failure_code)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {targets.length > pageSize && (
                <div className="toolbar" style={{ marginTop: 8, justifyContent: 'space-between' }}>
                  <span className="muted" style={{ fontSize: 12 }}>
                    {showAllTargets
                      ? `Showing all ${targets.length} targets`
                      : `Showing ${scopePage * pageSize + 1}–${Math.min((scopePage + 1) * pageSize, targets.length)} of ${targets.length}`}
                  </span>
                  <div style={{ display: 'flex', gap: 6 }}>
                    {!showAllTargets && (
                      <>
                        <button
                          type="button"
                          className="btn btn-ghost"
                          disabled={scopePage === 0}
                          onClick={() => setScopePage((p) => Math.max(0, p - 1))}
                        >
                          Prev
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost"
                          disabled={scopePage + 1 >= totalScopePages}
                          onClick={() => setScopePage((p) => p + 1)}
                        >
                          Next
                        </button>
                      </>
                    )}
                    <button
                      type="button"
                      className="btn btn-ghost"
                      onClick={() => setShowAllTargets((v) => !v)}
                    >
                      {showAllTargets ? 'Paginate (10/page)' : `Show all ${targets.length} records`}
                    </button>
                  </div>
                </div>
              )}
            </>
          )}

          <div className="toolbar approval-sticky-footer">
            <button className="btn btn-ghost" onClick={onCancel} type="button" disabled={busy}>
              Cancel
            </button>
            <button className="btn btn-primary" onClick={onApprove} type="button" disabled={busy}>
              {busy ? 'Executing…' : `Approve & Execute (${approvalTargetCount})`}
            </button>
          </div>
        </div>
      )}

      {clarification && (
        <div className="metric inspector-callout" style={{ marginTop: 10 }}>
          <p className="eyebrow">Clarification required</p>
          <b>{clarification.question}</b>
          <div className="toolbar" style={{ marginTop: 10, marginBottom: 0 }}>
            {canCompareAvailable && (
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => onRunSuggestedIntent(`Compare ${availableMatchedCount || interpreted?.product_ids?.length || 2} products.`)}
              >
                Compare {availableMatchedCount || interpreted?.product_ids?.length || 2} available products
              </button>
            )}
            <button type="button" className="btn btn-ghost" onClick={onDismiss}>
              Cancel
            </button>
          </div>
        </div>
      )}

      {retryAllowed && (
        <div className="metric inspector-callout" style={{ marginTop: 10 }}>
          <p className="eyebrow">Recoverable failure</p>
          <b>{outcomeMsg || 'A transient error occurred.'}</b>
          <div className="toolbar" style={{ marginTop: 10 }}>
            <button className="btn btn-primary" onClick={onRetry} type="button" disabled={busy}>
              Retry safely
            </button>
          </div>
        </div>
      )}

      {/* Level 2 & Level 3: Visual Workflow + Collapsible Technical Details */}
      {open && run && (
        <div className="inspector-body">
          <div className="inspector-trace-head">
            <span className="eyebrow">
              {run.status === 'completed'
                ? 'Completed execution trace'
                : run.status === 'running'
                  ? 'Live execution trace'
                  : 'Planned workflow graph'}
            </span>
            <span className="muted mono" style={{ fontSize: 11 }}>
              {run.intent.parser_source.replace(/_/g, ' ')} · {steps.length} planned · cost {run.plan.total_cost}
              {typeof run.plan.explored_states === 'number' ? ` · ${run.plan.explored_states} states explored` : ''}
            </span>
          </div>

          {optimization && (
            <dl className="workflow-optimization" aria-label="Planner state reuse">
              <div><dt>With current view</dt><dd>{steps.length} steps · cost {run.plan.total_cost}</dd></div>
              <div><dt>Same goal without view state</dt><dd>{optimization.baseline_step_count} steps · cost {optimization.baseline_cost}</dd></div>
              {optimization.reused_facts.length > 0 && (
                <div><dt>Reused state</dt><dd>{optimization.reused_facts.map((fact) => fact.replace(/_/g, ' ')).join(', ')}</dd></div>
              )}
              {optimization.skipped_actions.length > 0 && (
                <div><dt>Steps avoided</dt><dd>{optimization.skipped_actions.map((action) => action.toLowerCase().replace(/_/g, ' ')).join(', ')}</dd></div>
              )}
            </dl>
          )}

          {(steps.length > 0 || contextSkipped.length > 0) && (
            <div className="flow workflow-graph" role="list" aria-label="Execution workflow graph">
              {contextSkipped.map((sk, idx) => (
                <div key={`skip-${sk.action}`} className="flow-item workflow-step-row" role="listitem">
                  <span className="flow-index mono">S{idx + 1}</span>
                  <div className="node skipped">
                    <div className="node-main">
                      <span className="node-title">
                        <NodeIcon state="skipped" />
                        <b>{sk.action.replace(/_/g, ' ')}</b>
                      </span>
                      <div className="node-badges">
                        <span className="node-meta mono">{inferServiceDestination(sk.action)}</span>
                        <span className="pill slate">Skipped by context</span>
                      </div>
                    </div>
                    <details className="node-tech">
                      <summary>Context decision</summary>
                      <p>{sk.reason}</p>
                    </details>
                  </div>
                </div>
              ))}
              {steps.map((s, i) => {
                const { state, label: stLabel, event } = nodeStateForStep(
                  s.name,
                  s.requires_approval,
                  run,
                  events,
                  lifecycle,
                );
                const visualCls =
                  state === 'completed'
                    ? 'done'
                    : state === 'running'
                      ? 'active'
                      : state === 'failed'
                        ? 'failed'
                        : state === 'blocked'
                          ? 'blocked'
                          : state === 'awaiting_approval'
                            ? 'approval'
                            : 'pending';
                const statusPillCls =
                  state === 'completed'
                    ? 'mint'
                    : state === 'running'
                      ? 'iris'
                      : state === 'awaiting_approval'
                        ? 'amber'
                        : state === 'failed' || state === 'blocked'
                          ? 'rose'
                          : 'slate';
                const stepNum = String(i + 1).padStart(2, '0');
                return (
                  <div key={`${s.name}-${i}`} className="flow-item workflow-step-row" role="listitem">
                    {(i > 0 || contextSkipped.length > 0) && (
                      <i
                        className={`flow-link ${visualCls === 'active' ? 'live flow-active' : visualCls === 'done' ? 'live' : ''}`}
                        aria-hidden="true"
                      />
                    )}
                    <span className="flow-index mono">{stepNum}</span>
                    <div className={`node ${visualCls}`}>
                      <div className="node-main">
                        <span className="node-title">
                          <NodeIcon state={state} />
                          <b>{s.label || s.name.replace(/_/g, ' ')}</b>
                        </span>
                        <div className="node-badges">
                          <span className="node-meta mono">
                            {s.action_type === 'ui' ? 'UI' : 'Server'} · {inferServiceDestination(s.name)}
                          </span>
                          <span className={`pill ${statusPillCls}`}>{stLabel}</span>
                        </div>
                      </div>
                      <details className="node-tech">
                        <summary>Verification &amp; cost</summary>
                        <p className="mono">
                          action: {s.name} · cost {s.cost} · check: {s.verification}
                          {event ? ` · ${eventStatusLabel(event.status)} at ${new Date(event.created_at).toLocaleTimeString()}` : ''}
                        </p>
                      </details>
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          <dl className="workflow-verification" aria-label="Workflow verification">
            <div>
              <dt>Permission</dt>
              <dd>
                {perm
                  ? `${perm.role}: ${perm.allowed ? 'Authorized' : 'Denied'} — ${perm.reason}`
                  : run.plan.status === 'blocked_permission'
                    ? run.plan.reason || 'Denied by workspace role'
                    : 'Validated server-side against workspace membership'}
              </dd>
            </div>
            <div>
              <dt>Approval</dt>
              <dd>
                {run.status === 'blocked'
                  ? 'Blocked before write execution'
                  : run.plan.requires_approval
                    ? run.status === 'planned'
                      ? `Exact-scope confirmation required (${targets.length} record${targets.length === 1 ? '' : 's'})`
                      : run.approved_at
                        ? `Approved at ${new Date(run.approved_at).toLocaleTimeString()}`
                        : run.status === 'cancelled'
                          ? 'Cancelled — no writes executed'
                          : 'Write scope gated by approval'
                    : 'Read-only path — human approval not required'}
              </dd>
            </div>
            <div>
              <dt>UI verification</dt>
              <dd>
                {run.status === 'blocked'
                  ? 'Not executed — denied before dispatch'
                  : run.status === 'cancelled'
                    ? 'Not executed — approval cancelled'
                    : run.status === 'failed'
                      ? 'Failed — required destination state not verified'
                      : uiEvents.length > 0
                        ? `Passed — ${uiEvents.length} client UI action(s) confirmed`
                        : run.status === 'completed'
                          ? steps.length === 0
                            ? 'Not applicable — existing context already verified'
                            : 'Passed — destination state verified'
                          : run.status === 'planned'
                            ? 'Pending — awaiting approval'
                            : 'Pending — awaiting UI verification'}
              </dd>
            </div>
            <div>
              <dt>Server verification</dt>
              <dd>
                {run.status === 'blocked'
                  ? 'Not executed — blocked by policy'
                  : run.status === 'cancelled'
                    ? 'Not executed — cancelled before writes'
                    : run.status === 'failed'
                      ? 'Failed — server execution or assertion incomplete'
                      : serverEvents.length > 0
                        ? `Passed — ${serverEvents.length} server step(s) independently verified`
                        : run.status === 'completed'
                          ? 'Not applicable — read-only destination view check'
                          : run.status === 'planned'
                            ? 'Pending — awaiting exact-scope approval'
                            : 'Pending — awaiting server verification'}
              </dd>
            </div>
          </dl>

          {/* Level 3: Collapsible Technical Details */}
          <details className="inspector-tech">
            <summary>
              <ChevronDown size={14} aria-hidden="true" /> Technical details, planner diagnostics &amp; execution events
            </summary>
            <div className="inspector-tech-body">
              <dl className="inspector-meta">
                <div>
                  <dt>Original objective</dt>
                  <dd>{run.intent.raw_text || interpreted?.raw_text || '—'}</dd>
                </div>
                <div>
                  <dt>Structured intent &amp; constraints</dt>
                  <dd className="mono">
                    {run.intent.objective || interpreted?.objective || '—'}
                    {run.intent.transaction_reference ? ` · ${run.intent.transaction_reference}` : ''}
                    {run.intent.time_range_days ? ` · ${run.intent.time_range_days}d` : ''}
                    {Object.keys(run.intent.filters || {}).length > 0
                      ? ` · ${JSON.stringify(run.intent.filters)}`
                      : ''}
                  </dd>
                </div>
                <div>
                  <dt>Starting application state</dt>
                  <dd className="mono">{ctxLabel}</dd>
                </div>
                {originContext?.use_objective_reference !== undefined && (
                  <div>
                    <dt>Objective references</dt>
                    <dd>{originContext.use_objective_reference
                      ? originContext.objective_reference
                        ? 'Reference supplied: ' + originContext.objective_reference.kind
                        : 'Enabled, no record supplied'
                      : 'Disabled'}</dd>
                  </div>
                )}
                <div>
                  <dt>Goal facts &amp; Run ID</dt>
                  <dd className="mono">
                    [{run.plan.goal_facts?.join(', ') || '—'}] · {run.id} ·{' '}
                    {new Date(run.created_at).toLocaleString()}
                  </dd>
                </div>
              </dl>

              {eliminated.length > 0 && (
                <div className="workflow-eliminated">
                  <p className="eyebrow">
                    Eliminated or skipped actions ({eliminated.length})
                  </p>
                  <ul className="eliminated-list">
                    {eliminated.map((el) => (
                      <li key={el.action} className="mono">
                        {el.action}: {el.reason}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {events.length > 0 && (
                <ol className="workflow-events" aria-label="Execution events">
                  {[...events].sort((first, second) =>
                    Date.parse(first.created_at) - Date.parse(second.created_at) || first.id - second.id
                  ).map((event) => (
                    <li key={event.id}>
                      <span className={'dot tone-' + eventTone(event.status)} aria-hidden="true" />
                      <span className="workflow-event-label">
                        <b>{event.action.replace(/_/g, ' ')}</b>
                        <span>{eventStatusLabel(event.status)}</span>
                      </span>
                      <time className="mono" dateTime={event.created_at}>{new Date(event.created_at).toLocaleTimeString()}</time>
                    </li>
                  ))}
                </ol>
              )}
            </div>
          </details>

          <button className="quiet audit-link" type="button" onClick={onOpenActivity}>
            Open in Activity audit history
          </button>
        </div>
      )}
    </section>
  );
}
