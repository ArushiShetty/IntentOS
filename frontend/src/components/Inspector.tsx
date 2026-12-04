import { useEffect, useState } from 'react';
import {
  eventStatusLabel,
  eventTone,
  humanFailureReason,
  objectiveTitle,
  runLabel,
  runTone,
} from '../lib/status';
import type { IntentContext, RunEvent, RunRecord, StructuredIntent } from '../types';

interface InspectorProps {
  run: RunRecord | null;
  events: RunEvent[];
  interpreted: StructuredIntent | null;
  originContext: IntentContext | null;
  clarification: { question: string; type?: string | null } | null;
  open: boolean;
  busy: boolean;
  onToggle: () => void;
  onApprove: () => void;
  onRetry: () => void;
  onCancel: () => void;
  onOpenActivity: () => void;
}

export function Inspector({
  run,
  events,
  interpreted,
  originContext,
  clarification,
  open,
  busy,
  onToggle,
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

  if (!run && !clarification) return null;

  const tone = run ? runTone(run.status) : 'amber';
  const label = run ? runLabel(run) : 'Clarification required';
  const title = run ? objectiveTitle(run.intent.objective) : 'Clarification needed';

  const steps = run?.plan?.steps || [];
  const eliminated = run?.plan?.eliminated_steps || [];
  const perm = run?.plan?.permission_decision;
  const targets = run?.plan?.proposed_targets || [];
  const excluded = run?.plan?.excluded_summary;
  const serverEvents = events.filter((e) => e.status === 'server_verified');
  const uiEvents = events.filter((e) => e.status === 'ui_confirmed');
  const retryAllowed = Boolean(run?.status === 'failed' && run?.result?.retry_allowed);
  const isApprovalPending = Boolean(run && run.status === 'planned' && run.plan.requires_approval);
  const outcomeMsg =
    (typeof run?.result?.message === 'string' && run.result.message) ||
    (typeof run?.result?.error === 'string' && run.result.error) ||
    run?.plan?.reason ||
    null;

  const pageSize = 10;
  const totalScopePages = Math.max(1, Math.ceil(targets.length / pageSize));
  const visibleTargets = showAllTargets
    ? targets
    : targets.slice(scopePage * pageSize, (scopePage + 1) * pageSize);

  const ctxLabel = originContext
    ? [
        originContext.current_view,
        originContext.transaction_reference ? originContext.transaction_reference : null,
        originContext.product_ids?.length ? `${originContext.product_ids.length} products` : null,
      ]
        .filter(Boolean)
        .join(' · ')
    : 'overview';

  return (
    <section className={`inspector ${open || isApprovalPending || retryAllowed || Boolean(clarification) ? '' : 'collapsed'}`} aria-live="polite">
      <div className="inspector-head">
        <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
          <span className="eyebrow">Workflow</span>
          <strong>{title}</strong>
          {run && (
            <span className="muted" style={{ fontSize: 13 }}>
              {steps.length} step{steps.length === 1 ? '' : 's'}
              {eliminated.length > 0 ? ` · ${eliminated.length} skipped by context` : ''}
            </span>
          )}
        </div>
        <div className="inspector-actions">
          <span className={`pill ${tone}`}>{label}</span>
          <button className="quiet" onClick={onToggle} type="button">
            {open ? 'Hide details' : 'View workflow'}
          </button>
        </div>
      </div>

      {isApprovalPending && run && (
        <div className="metric inspector-callout approval" data-testid="approval-gate-panel" style={{ marginTop: 10 }}>
          <div className="inspector-head">
            <div>
              <p className="eyebrow">Exact-scope approval required</p>
              <b>
                Proposing {targets.length} support ticket{targets.length === 1 ? '' : 's'}
                {run.intent.time_range_days ? ` (last ${run.intent.time_range_days} days)` : ''}
              </b>
            </div>
            {excluded && (
              <span className="muted" style={{ fontSize: 13 }}>
                Failed in range: {excluded.total_failed_in_range ?? targets.length} · Already ticketed (excluded):{' '}
                {excluded.already_have_ticket ?? 0} · Eligible: {excluded.eligible_without_ticket ?? targets.length}
              </span>
            )}
          </div>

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

          <div className="toolbar" style={{ marginTop: 10 }}>
            <button className="btn btn-ghost" onClick={onCancel} type="button" disabled={busy}>
              Cancel
            </button>
            <button className="btn btn-primary" onClick={onApprove} type="button" disabled={busy}>
              {busy ? 'Executing…' : `Approve & Execute (${targets.length})`}
            </button>
          </div>
        </div>
      )}

      {clarification && (
        <div className="metric inspector-callout" style={{ marginTop: 10 }}>
          <p className="eyebrow">Clarification required</p>
          <b>{clarification.question}</b>
        </div>
      )}

      {retryAllowed && (
        <div className="metric inspector-callout" style={{ marginTop: 10 }}>
          <p className="eyebrow">Recoverable failure</p>
          <b>{outcomeMsg || 'A transient error occurred.'}</b>
          <div className="toolbar">
            <button className="btn btn-primary" onClick={onRetry} type="button" disabled={busy}>
              Retry safely
            </button>
          </div>
        </div>
      )}

      {open && (
        <div className="inspector-body">
          <dl className="inspector-meta">
            <div>
              <dt>Original objective</dt>
              <dd>{run?.intent.raw_text || interpreted?.raw_text || '—'}</dd>
            </div>
            <div>
              <dt>Interpreted constraints</dt>
              <dd>
                {run?.intent.objective || interpreted?.objective || '—'}
                {run?.intent.transaction_reference ? ` · ${run.intent.transaction_reference}` : ''}
                {run?.intent.time_range_days ? ` · ${run.intent.time_range_days}d` : ''}
                {Object.keys(run?.intent.filters || {}).length > 0
                  ? ` · ${JSON.stringify(run?.intent.filters)}`
                  : ''}
              </dd>
            </div>
            <div>
              <dt>Origin context (when submitted)</dt>
              <dd>{ctxLabel}</dd>
            </div>
          </dl>

          {steps.length > 0 && (
            <div className="flow" role="list">
              {steps.map((s, i) => {
                const ev = events.find((e) => e.action === s.name);
                const cls =
                  ev?.status === 'server_verified' || ev?.status === 'ui_confirmed'
                    ? 'done'
                    : ev?.status === 'failed' || ev?.status === 'blocked'
                      ? 'blocked'
                      : run?.status === 'completed'
                        ? 'done'
                        : run?.status === 'running'
                          ? 'active'
                          : 'pending';
                return (
                  <span key={`${s.name}-${i}`} className="flow-item" role="listitem">
                    {i > 0 && <i className={`flow-link ${cls === 'done' || cls === 'active' ? 'live' : ''}`} />}
                    <span className={`node ${cls}`} title={`${s.verification} (cost ${s.cost})`}>
                      {s.name.replace(/_/g, ' ')}
                    </span>
                  </span>
                );
              })}
            </div>
          )}

          {run && (
            <p className="inspector-stats">
              <span>{steps.length} planned actions</span>
              <span>Graph cost {run.plan.total_cost}</span>
              <span>{eliminated.length} eliminated</span>
              {typeof run.plan.explored_states === 'number' && <span>{run.plan.explored_states} states explored</span>}
              <span>{run.intent.parser_source}</span>
            </p>
          )}

          <div className="inspector-grid">
            <article>
              <p className="eyebrow">Permission</p>
              <p>
                {perm
                  ? `${perm.role}: ${perm.allowed ? 'Authorized' : 'Denied'} — ${perm.reason}`
                  : run?.plan.status === 'blocked_permission'
                    ? run.plan.reason || 'Denied by workspace role'
                    : 'Validated server-side against workspace membership'}
              </p>
            </article>
            <article>
              <p className="eyebrow">Approval</p>
              <p>
                {run?.plan.requires_approval
                  ? run.status === 'planned'
                    ? `Exact-scope confirmation required (${targets.length} record${targets.length === 1 ? '' : 's'})`
                    : run.approved_at
                      ? `Approved at ${new Date(run.approved_at).toLocaleTimeString()}`
                      : 'Write scope gated by approval'
                  : 'Read-only path — human approval not required'}
              </p>
            </article>
            <article>
              <p className="eyebrow">UI verification</p>
              <p>
                {uiEvents.length > 0
                  ? `${uiEvents.length} client UI action(s) confirmed`
                  : run?.status === 'completed'
                    ? 'Destination state verified'
                    : 'Awaiting client confirmation'}
              </p>
            </article>
            <article>
              <p className="eyebrow">Server verification</p>
              <p>
                {serverEvents.length > 0
                  ? `${serverEvents.length} server step(s) independently verified`
                  : 'Pending server execution events'}
              </p>
            </article>
          </div>

          {events.length > 0 && (
            <div className="timeline">
              {events.map((e) => (
                <div key={e.id}>
                  <span className={`dot tone-${eventTone(e.status)}`} />
                  <span>
                    <b>{e.action.replace(/_/g, ' ')}</b> — {eventStatusLabel(e.status)}
                  </span>
                  <span className="mono">{new Date(e.created_at).toLocaleTimeString()}</span>
                </div>
              ))}
            </div>
          )}

          {outcomeMsg && !retryAllowed && <p className="inspector-outcome">{outcomeMsg}</p>}

          {run && (
            <button className="quiet audit-link" type="button" onClick={onOpenActivity}>
              Open audit history
            </button>
          )}
        </div>
      )}
    </section>
  );
}
