import { useState } from 'react';

import { api } from '../api';
import type { RunEvent, RunRecord } from '../types';

interface HistoryViewProps {
  runs: RunRecord[];
  actorDisplayName: string;
}

const OBJECTIVE_TITLES: Record<string, string> = {
  investigate_payment: 'Investigate Failed Payment',
  filter_payments: 'Filter Payments',
  triage_failed_payments: 'Triage Unresolved Failed Payments',
  list_tickets: 'Support Tickets',
  monthly_report: 'Monthly Operations Report',
  compare_products: 'Compare Three Products',
  manual_create_ticket: 'Manual Ticket Created',
  manual_update_ticket: 'Manual Ticket Updated',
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
};

function formatDetail(detail: Record<string, unknown>): string {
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

export function HistoryView({ runs, actorDisplayName }: HistoryViewProps) {
  const [expandedRunId, setExpandedRunId] = useState<string | null>(null);
  const [eventsByRun, setEventsByRun] = useState<Record<string, RunEvent[]>>({});
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>('all');

  const filteredRuns = statusFilter === 'all' ? runs : runs.filter((r) => r.status === statusFilter);

  async function toggleEvents(runId: string) {
    if (expandedRunId === runId) {
      setExpandedRunId(null);
      return;
    }
    setExpandedRunId(runId);
    if (!eventsByRun[runId]) {
      setLoadingId(runId);
      try {
        const res = await api.getRun(undefined, runId);
        setEventsByRun((prev) => ({ ...prev, [runId]: res.events }));
      } finally {
        setLoadingId(null);
      }
    }
  }

  return (
    <section className="panel compact-panel">
      <div className="panel-head">
        <div>
          <p className="eyebrow">AUDIT LOG</p>
          <h2>Workflow History</h2>
        </div>
        <span className="badge neutral">{filteredRuns.length} run(s)</span>
      </div>

      <div className="filter-pills" style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap', marginBottom: '0.9rem' }}>
        {(['all', 'completed', 'planned', 'blocked', 'failed'] as const).map((status) => (
          <button
            key={status}
            type="button"
            className={statusFilter === status ? 'btn-primary small-btn' : 'btn-ghost small-btn'}
            onClick={() => setStatusFilter(status)}
          >
            {status === 'all' ? 'All' : STATUS_LABELS[status] || status}
          </button>
        ))}
      </div>

      {filteredRuns.length === 0 ? (
        <p className="muted-copy">
          {runs.length === 0
            ? 'No workflow runs recorded yet. Submit a goal in Intent Studio.'
            : 'No workflow runs match this status filter.'}
        </p>
      ) : (
        <div className="run-history-list">
          {filteredRuns.map((run) => {
            const isOpen = expandedRunId === run.id;
            const events = eventsByRun[run.id] || [];
            return (
              <div key={run.id} className="history-card">
                <div className="history-head">
                  <div>
                    <div className="history-title-row">
                      <strong>{OBJECTIVE_TITLES[run.intent.objective] || run.intent.objective}</strong>
                      <span className={`badge status-${run.status}`}>
                        {STATUS_LABELS[run.status] || run.status}
                      </span>
                    </div>
                    <p className="history-prompt">“{run.intent.raw_text}”</p>
                    <p className="muted-sub">
                      Initiated by {run.actor_name || run.actor_email || actorDisplayName} ·{' '}
                      {run.plan.steps.length} step(s) · {new Date(run.created_at).toLocaleString()}
                    </p>
                  </div>
                  <button type="button" className="btn-secondary" onClick={() => toggleEvents(run.id)}>
                    {isOpen ? 'Hide timeline' : 'View timeline'}
                  </button>
                </div>

                {isOpen && (
                  <div className="events-box">
                    {loadingId === run.id ? (
                      <p className="muted-copy">Loading timeline…</p>
                    ) : (
                      <ul className="event-timeline">
                        {events.map((ev) => (
                          <li key={ev.id}>
                            <span className="mono">{ev.action}</span>
                            <span className={`badge status-${ev.status}`}>
                              {STATUS_LABELS[ev.status] || ev.status}
                            </span>
                            <span className="muted-sub">{formatDetail(ev.detail)}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
