import { useState } from 'react';
import { X } from 'lucide-react';

import { api } from '../api';
import { eventStatusLabel, eventTone, objectiveTitle, runLabel, runTone } from '../lib/status';
import type { RunEvent, RunRecord } from '../types';

interface HistoryViewProps {
  runs: RunRecord[];
  actorDisplayName: string;
}

export function HistoryView({ runs, actorDisplayName }: HistoryViewProps) {
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [expandedRunId, setExpandedRunId] = useState<string | null>(null);
  const [eventsByRun, setEventsByRun] = useState<Record<string, RunEvent[]>>({});
  const [loadingId, setLoadingId] = useState<string | null>(null);

  const filteredRuns = runs.filter((r) => {
    if (statusFilter !== 'all' && r.status !== statusFilter) return false;
    if (search.trim()) {
      const q = search.trim().toLowerCase();
      const hay = `${r.intent.raw_text} ${objectiveTitle(r.intent.objective)}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  async function openRun(runId: string) {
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

  const activeRun = runs.find((r) => r.id === expandedRunId) ?? null;
  const activeEvents = activeRun ? eventsByRun[activeRun.id] || [] : [];

  return (
    <>
      <div className="page-head">
        <p className="eyebrow">Activity</p>
        <h1>Audit history</h1>
        <p>
          Server-scoped workflow and manual ticket mutation records. Admins see workspace-wide history; operators and viewers see their own runs.
        </p>
      </div>

      <div className="toolbar">
        <input
          type="search"
          className="inline-search"
          placeholder="Search objectives…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          aria-label="Search activity"
        />
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          aria-label="Filter activity by status"
        >
          <option value="all">All statuses</option>
          <option value="completed">Completed</option>
          <option value="planned">Awaiting approval</option>
          <option value="cancelled">Cancelled</option>
          <option value="blocked">Blocked</option>
          <option value="failed">Needs attention</option>
        </select>
      </div>

      <div className="table">
        <table>
          <thead>
            <tr>
              <th>When</th>
              <th>Objective</th>
              <th>Source</th>
              <th>Status</th>
              <th>Actor</th>
              <th>Details</th>
            </tr>
          </thead>
          <tbody>
            {filteredRuns.length === 0 && (
              <tr>
                <td colSpan={6} className="empty">
                  {runs.length === 0
                    ? 'No workflow runs recorded yet. Submit an objective to record history.'
                    : 'No runs match the current filter.'}
                </td>
              </tr>
            )}
            {filteredRuns.map((run) => {
              const isManual = run.intent.objective.startsWith('manual_');
              return (
                <tr key={run.id} className={expandedRunId === run.id ? 'selected' : undefined}>
                  <td className="mono">
                    {new Date(run.created_at).toLocaleString('en-GB', {
                      day: 'numeric',
                      month: 'short',
                      hour: '2-digit',
                      minute: '2-digit',
                    })}
                  </td>
                  <td className="cell-wrap">
                    <b>{objectiveTitle(run.intent.objective)}</b>
                    <div className="muted">“{run.intent.raw_text}”</div>
                  </td>
                  <td>
                    <span className={`pill ${isManual ? 'slate' : 'iris'}`}>
                      {isManual ? 'Manual action' : 'Intent-driven'}
                    </span>
                  </td>
                  <td>
                    <span className={`pill ${runTone(run.status)}`}>{runLabel(run)}</span>
                  </td>
                  <td>{run.actor_name || run.actor_email || actorDisplayName}</td>
                  <td style={{ whiteSpace: 'nowrap' }}>
                    <button type="button" className="btn btn-ghost" onClick={() => openRun(run.id)}>
                      {expandedRunId === run.id ? 'Hide timeline' : 'View timeline'}
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {activeRun && (
        <div className="drawer-backdrop" onClick={() => setExpandedRunId(null)}>
          <aside className="drawer" onClick={(e) => e.stopPropagation()}>
            <div className="inspector-head">
              <div>
                <p className="eyebrow">{objectiveTitle(activeRun.intent.objective)}</p>
                <h2 style={{ margin: '6px 0 0', fontFamily: 'var(--heading)' }}>Execution timeline</h2>
              </div>
              <button className="quiet" type="button" onClick={() => setExpandedRunId(null)} aria-label="Close">
                <X size={16} />
              </button>
            </div>
            <p>“{activeRun.intent.raw_text}”</p>
            <p className="muted">
              Run ID: <span className="mono">{activeRun.id}</span> · Cost: {activeRun.plan.total_cost}
            </p>
            {loadingId === activeRun.id ? (
              <p className="muted">Loading verification events…</p>
            ) : (
              <div className="timeline event-timeline">
                {activeEvents.map((ev) => (
                  <div key={ev.id}>
                    <span className={`dot tone-${eventTone(ev.status)}`} />
                    <span>
                      <b>{ev.action.replace(/_/g, ' ')}</b> — {eventStatusLabel(ev.status)}
                    </span>
                    <span className="mono">{new Date(ev.created_at).toLocaleTimeString()}</span>
                  </div>
                ))}
              </div>
            )}
          </aside>
        </div>
      )}
    </>
  );
}
