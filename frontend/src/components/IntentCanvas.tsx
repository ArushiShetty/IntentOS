import { useEffect, useState } from 'react';

import { api } from '../api';
import type {
  IntentContext,
  Role,
  RunEvent,
  RunRecord,
  StructuredIntent,
  Transaction,
} from '../types';

interface IntentCanvasProps {
  token: string;
  role: Role;
  contextTx: Transaction | null;
  onClearContextTx: () => void;
  onDataMutated: () => Promise<void>;
}

const EXAMPLE_INTENTS = [
  'Find why PAY-SYN-1001 failed.',
  'Investigate failed payments from the last 7 days and create tickets for unresolved cases.',
  "Prepare a report using last month's data.",
  'Compare these three products.',
];

export function IntentCanvas({
  token,
  role,
  contextTx,
  onClearContextTx,
  onDataMutated,
}: IntentCanvasProps) {
  const [goalText, setGoalText] = useState(
    contextTx ? 'Find why this payment failed.' : EXAMPLE_INTENTS[0],
  );
  const [intent, setIntent] = useState<StructuredIntent | null>(null);
  const [run, setRun] = useState<RunRecord | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [simulateFault, setSimulateFault] = useState(false);
  const [busy, setBusy] = useState<'idle' | 'planning' | 'approving' | 'executing'>('idle');
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (contextTx) {
      setGoalText('Find why this payment failed.');
    }
  }, [contextTx]);

  const currentContext: IntentContext = contextTx
    ? {
        current_view: 'transaction_detail',
        transaction_id: contextTx.id,
        transaction_reference: contextTx.reference,
        loaded_transactions: true,
      }
    : {
        current_view: 'overview',
        loaded_transactions: false,
      };

  async function handleInterpretAndPlan(e?: React.FormEvent) {
    if (e) e.preventDefault();
    setBusy('planning');
    setError(null);
    setRun(null);
    setEvents([]);
    try {
      const interpreted = await api.interpretIntent(token, goalText, currentContext);
      setIntent(interpreted);
      const planned = await api.planRun(token, interpreted, currentContext);
      setRun(planned.run);
      setEvents(planned.events);
      await onDataMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to interpret and plan intent.');
    } finally {
      setBusy('idle');
    }
  }

  async function handleApprove() {
    if (!run) return;
    setBusy('approving');
    setError(null);
    try {
      const res = await api.approveRun(token, run.id);
      setRun(res.run);
      setEvents(res.events);
      await onDataMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Approval failed.');
    } finally {
      setBusy('idle');
    }
  }

  async function handleExecute(forceNoFault = false) {
    if (!run) return;
    setBusy('executing');
    setError(null);
    try {
      const res = await api.executeRun(token, run.id, forceNoFault ? false : simulateFault);
      setRun(res.run);
      setEvents(res.events);
      await onDataMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Execution failed.');
    } finally {
      setBusy('idle');
    }
  }

  const pipeline = [
    { key: 'Interpret', done: Boolean(intent), active: busy === 'planning' },
    { key: 'Plan', done: Boolean(run && run.plan.steps.length > 0), active: false },
    {
      key: 'Approve',
      done: Boolean(run && (!run.plan.requires_approval || run.status === 'approved' || run.status === 'completed')),
      active: busy === 'approving' || run?.status === 'planned' && run.plan.requires_approval,
    },
    { key: 'Execute', done: run?.status === 'completed', active: busy === 'executing' },
    { key: 'Verify', done: run?.status === 'completed', active: false },
  ];

  return (
    <div className="canvas-stack">
      <section className="panel">
        <div className="panel-head">
          <div>
            <p className="eyebrow">INTENT CANVAS / SHORTEST-PATH ENGINE</p>
            <h2>Declare Business Goal</h2>
          </div>
          <span className={`badge role-${role}`}>role: {role}</span>
        </div>

        {contextTx && (
          <div className="context-pill-bar">
            <span>
              Active context: <strong className="mono">{contextTx.reference}</strong> (from Transaction Detail —
              planner skips redundant navigation)
            </span>
            <button type="button" className="btn-link" onClick={onClearContextTx}>
              Clear context
            </button>
          </div>
        )}

        <form onSubmit={handleInterpretAndPlan} className="intent-bar">
          <input
            type="text"
            className="input intent-input"
            value={goalText}
            onChange={(e) => setGoalText(e.target.value)}
            placeholder="Describe a payment operations goal…"
            aria-label="Business intent"
          />
          <button type="submit" className="btn-primary" disabled={busy !== 'idle' || !goalText.trim()}>
            {busy === 'planning' ? 'Interpreting & Planning…' : 'Interpret & Plan'}
          </button>
        </form>

        <div className="chip-row">
          {EXAMPLE_INTENTS.map((ex) => (
            <button
              key={ex}
              type="button"
              className="chip"
              onClick={() => setGoalText(ex)}
            >
              {ex}
            </button>
          ))}
        </div>

        <label className="fault-toggle">
          <input
            type="checkbox"
            checked={simulateFault}
            onChange={(e) => setSimulateFault(e.target.checked)}
          />
          <span>Demo-only: simulate transient read timeout on first execution (tests recovery retry)</span>
        </label>

        <div className="pipeline-bar" aria-label="Workflow stages">
          {pipeline.map((stage, i) => (
            <div
              key={stage.key}
              className={`pipeline-step ${stage.done ? 'done' : ''} ${stage.active ? 'active' : ''}`}
            >
              <span className="step-num">{i + 1}</span>
              <span>{stage.key}</span>
            </div>
          ))}
        </div>

        {error && (
          <div className="alert-banner danger" role="alert">
            {error}
          </div>
        )}
      </section>

      {intent && run && (
        <div className="canvas-grid">
          <section className="panel">
            <div className="panel-head">
              <div>
                <p className="eyebrow">1. STRUCTURED INTERPRETATION</p>
                <h3>{intent.objective}</h3>
              </div>
              <span className="badge neutral">
                {intent.parser_source}
                {intent.model_id ? ` · ${intent.model_id}` : ''}
              </span>
            </div>

            <dl className="kv-list">
              <div>
                <dt>Mode</dt>
                <dd>{intent.write_intent ? 'Write (requires approval & operator/admin)' : 'Read-only'}</dd>
              </div>
              <div>
                <dt>Target Entities</dt>
                <dd className="mono">{intent.target_entities.join(', ') || 'none'}</dd>
              </div>
              <div>
                <dt>Reference / Time Range</dt>
                <dd className="mono">
                  {intent.transaction_reference || (intent.time_range_days ? `last ${intent.time_range_days} days` : '—')}
                </dd>
              </div>
              <div>
                <dt>Required Outputs</dt>
                <dd className="mono">{intent.required_outputs.join(', ') || '—'}</dd>
              </div>
            </dl>

            {intent.clarification_needed && (
              <div className="alert-banner gate">
                <strong>Clarification needed:</strong> {intent.clarification_question}
              </div>
            )}

            {intent.unsupported_reason && (
              <div className="alert-banner neutral">
                <strong>{intent.planned_placeholder ? 'Planned P1 Placeholder:' : 'Unsupported:'}</strong>{' '}
                {intent.unsupported_reason}
              </div>
            )}
          </section>

          <section className="panel">
            <div className="panel-head">
              <div>
                <p className="eyebrow">2. SHORTEST VALID WORKFLOW PLAN</p>
                <h3>
                  {run.plan.steps.length} steps · Cost {run.plan.total_cost}
                </h3>
              </div>
              <span className={`badge status-${run.status}`}>{run.status}</span>
            </div>

            <p className="muted-sub">
              Initial facts: <code className="mono">{run.plan.initial_facts.join(', ') || 'none (cold start)'}</code>
            </p>
            <p className="muted-sub">
              Goal facts: <code className="mono">{run.plan.goal_facts.join(', ') || 'none'}</code>
            </p>

            {run.plan.reason && (
              <div className="alert-banner danger">{run.plan.reason}</div>
            )}

            <ol className="plan-steps-list">
              {run.plan.steps.map((step, idx) => (
                <li key={step.name} className="plan-step-card">
                  <div className="plan-step-top">
                    <strong>
                      {idx + 1}. {step.label}
                    </strong>
                    <div className="badge-row">
                      <span className="badge neutral">cost {step.cost}</span>
                      {step.requires_approval && <span className="badge status-approved">approval gate</span>}
                    </div>
                  </div>
                  <p className="mono-sub">
                    {step.name} · roles: {step.roles.join(', ')}
                  </p>
                  <p className="muted-sub">Verify: {step.verification}</p>
                </li>
              ))}
            </ol>

            {run.status !== 'blocked' && run.plan.steps.length > 0 && (
              <div className="action-bar">
                {run.plan.requires_approval && run.status === 'planned' && (
                  <button type="button" className="btn-gate" onClick={handleApprove} disabled={busy !== 'idle'}>
                    {busy === 'approving' ? 'Approving…' : 'Approve Write Plan'}
                  </button>
                )}
                {(run.status === 'approved' || (!run.plan.requires_approval && run.status === 'planned')) && (
                  <button type="button" className="btn-primary" onClick={() => handleExecute(false)} disabled={busy !== 'idle'}>
                    {busy === 'executing' ? 'Executing & Verifying…' : 'Execute & Verify'}
                  </button>
                )}
                {run.status === 'failed' && Boolean(run.result.retry_allowed) && (
                  <button type="button" className="btn-gate" onClick={() => handleExecute(true)} disabled={busy !== 'idle'}>
                    Retry Without Fault (Recover)
                  </button>
                )}
              </div>
            )}
          </section>
        </div>
      )}

      {run && (run.status === 'completed' || run.status === 'failed' || events.length > 0) && (
        <div className="canvas-grid">
          <section className="panel">
            <p className="eyebrow">3. VERIFIED EXECUTION RESULT</p>
            <h3>Outcome: {run.status}</h3>
            {run.status === 'failed' && (
              <div className="alert-banner danger">
                {String(run.result.error || 'Execution failed.')}
              </div>
            )}
            {run.status === 'completed' && <ResultPanel result={run.result} />}
            {run.status !== 'completed' && run.status !== 'failed' && (
              <p className="muted-copy">Awaiting execution.</p>
            )}
          </section>

          <section className="panel">
            <p className="eyebrow">4. AUDIT EVENTS TRACE</p>
            <h3>Persisted Run Events</h3>
            <ul className="event-timeline">
              {events.map((ev) => (
                <li key={ev.id}>
                  <span className="mono">{ev.action}</span>
                  <span className={`badge status-${ev.status}`}>{ev.status}</span>
                  <span className="muted-sub">{formatEventSummary(ev.detail)}</span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}
    </div>
  );
}

function formatAmount(minor: unknown, currency = 'INR'): string {
  const num = typeof minor === 'number' ? minor : 0;
  return `${currency} ${(num / 100).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
}

function formatEventSummary(detail: Record<string, unknown>): string {
  const entries = Object.entries(detail).filter(([, v]) => v !== null && v !== undefined);
  if (entries.length === 0) return 'Recorded';
  return entries
    .map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(', ') || 'none' : String(v)}`)
    .join(' · ');
}

function ResultPanel({ result }: { result: Record<string, unknown> }) {
  const objective = String(result.objective || '');

  if (objective === 'investigate_payment') {
    const tx = (result.transaction || {}) as Record<string, unknown>;
    const ticket = result.related_ticket as Record<string, unknown> | null | undefined;
    return (
      <dl className="kv-list">
        <div>
          <dt>Payment Reference</dt>
          <dd className="mono">{String(tx.reference || '—')}</dd>
        </div>
        <div>
          <dt>Status & Failure Code</dt>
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
          <dd>{ticket ? `${String(ticket.status)} (${String(ticket.summary)})` : 'No ticket opened yet'}</dd>
        </div>
      </dl>
    );
  }

  if (objective === 'triage_failed_payments') {
    const created = (result.created_tickets || []) as Record<string, unknown>[];
    const verifiedIds = (result.verified_ticket_ids || []) as string[];
    return (
      <div className="detail-stack">
        <p className="muted-copy">
          Found <strong>{String(result.unresolved_found ?? 0)}</strong> unresolved failed payments. Created and
          verified <strong>{verifiedIds.length}</strong> support tickets in database.
        </p>
        {created.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Payment Ref</th>
                  <th>Failure Code</th>
                  <th>Ticket Status</th>
                </tr>
              </thead>
              <tbody>
                {created.map((tk) => (
                  <tr key={String(tk.id)}>
                    <td className="mono">{String(tk.transaction_reference || tk.transaction_id)}</td>
                    <td className="mono muted">{String(tk.failure_code || '—')}</td>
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
    return (
      <div className="detail-stack">
        <dl className="kv-list">
          <div>
            <dt>Total Transactions (Last 30 Days)</dt>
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
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Category</th>
                <th>Key</th>
                <th>Count</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(statusBreakdown).map(([k, v]) => (
                <tr key={`st-${k}`}>
                  <td>status</td>
                  <td className="mono">{k}</td>
                  <td className="mono">{v}</td>
                </tr>
              ))}
              {Object.entries(failureCodes).map(([k, v]) => (
                <tr key={`fc-${k}`}>
                  <td>failure_code</td>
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

  return <p className="muted-copy">Workflow completed.</p>;
}
