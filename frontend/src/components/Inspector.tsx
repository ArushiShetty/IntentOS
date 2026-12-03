import { eventStatusLabel, eventTone, objectiveTitle, runLabel, runTone } from '../lib/status';
import type { NavTab, RunEvent, RunRecord, StructuredIntent, Transaction } from '../types';

interface InspectorProps {
  run: RunRecord | null;
  events: RunEvent[];
  interpreted: StructuredIntent | null;
  clarification: { question: string; type?: string | null } | null;
  currentService: NavTab;
  selectedTransaction: Transaction | null;
  selectedProductIds: string[];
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
  clarification,
  currentService,
  selectedTransaction,
  selectedProductIds,
  open,
  busy,
  onToggle,
  onApprove,
  onRetry,
  onCancel,
  onOpenActivity,
}: InspectorProps) {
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
  const outcomeMsg =
    (typeof run?.result?.message === 'string' && run.result.message) ||
    (typeof run?.result?.error === 'string' && run.result.error) ||
    run?.plan?.reason ||
    null;

  return (
    <section className={`inspector ${open ? '' : 'collapsed'}`} aria-live="polite">
      <div className="inspector-head">
        <div>
          <p className="eyebrow">Workflow inspector</p>
          <strong>{title}</strong>
        </div>
        <div className="inspector-actions">
          <span className={`pill ${tone}`}>{label}</span>
          <button className="quiet" onClick={onToggle} type="button">
            {open ? 'Collapse' : 'Expand'}
          </button>
        </div>
      </div>

      {open && (
        <div className="inspector-body">
          <dl className="inspector-meta">
            <div>
              <dt>Objective</dt>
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
              <dt>Application context</dt>
              <dd>
                {currentService}
                {selectedTransaction ? ` · ${selectedTransaction.reference}` : ''}
                {selectedProductIds.length ? ` · ${selectedProductIds.length} products` : ''}
              </dd>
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
              <span>Cost {run.plan.total_cost}</span>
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

          {clarification && (
            <div className="metric inspector-callout">
              <p className="eyebrow">Clarification required</p>
              <b>{clarification.question}</b>
            </div>
          )}

          {run && run.status === 'planned' && run.plan.requires_approval && (
            <div className="metric inspector-callout approval" data-testid="approval-gate-panel">
              <p className="eyebrow">Approval required</p>
              <b>Confirm exact write scope ({targets.length} eligible record{targets.length === 1 ? '' : 's'})</b>
              {targets.length > 0 && (
                <ul>
                  {targets.slice(0, 8).map((t) => (
                    <li key={t.id}>
                      <span className="mono">{t.reference}</span> — {t.customer_label} (₹{(t.amount_minor / 100).toLocaleString('en-IN')})
                    </li>
                  ))}
                  {targets.length > 8 && <li>…and {targets.length - 8} more record(s)</li>}
                </ul>
              )}
              {excluded && (
                <p className="muted">
                  In range: {excluded.total_failed_in_range ?? 0} · Already ticketed: {excluded.already_have_ticket ?? 0} · Eligible: {excluded.eligible_without_ticket ?? 0}
                </p>
              )}
              <div className="toolbar">
                <button className="btn btn-ghost" onClick={onCancel} type="button" disabled={busy}>
                  Cancel
                </button>
                <button className="btn btn-primary" onClick={onApprove} type="button" disabled={busy}>
                  Approve &amp; Execute
                </button>
              </div>
            </div>
          )}

          {retryAllowed && (
            <div className="metric inspector-callout">
              <p className="eyebrow">Recoverable failure</p>
              <b>{outcomeMsg || 'A transient error occurred.'}</b>
              <div className="toolbar">
                <button className="btn btn-primary" onClick={onRetry} type="button" disabled={busy}>
                  Retry safely
                </button>
              </div>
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
