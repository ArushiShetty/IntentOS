import { useEffect, useState } from 'react';
import { X } from 'lucide-react';

import { api } from '../api';
import { eventStatusLabel, eventTone, objectiveTitle, runLabel, runTone } from '../lib/status';
import type { ActivityFilters, Role, RunEvent, RunRecord, WorkspaceMember } from '../types';

interface HistoryViewProps {
  runs: RunRecord[];
  totalCount?: number | null;
  page?: number;
  loading?: boolean;
  viewerRole: Role;
  filters: ActivityFilters;
  members: WorkspaceMember[];
  onFiltersChange: (next: ActivityFilters) => void;
  onPageChange: (nextPage: number) => void;
}

export function HistoryView({
  runs,
  totalCount = null,
  page = 0,
  loading = false,
  viewerRole,
  filters,
  members,
  onFiltersChange,
  onPageChange,
}: HistoryViewProps) {
  const [expandedRunId, setExpandedRunId] = useState<string | null>(null);
  const [eventsByRun, setEventsByRun] = useState<Record<string, RunEvent[]>>({});
  const [loadingId, setLoadingId] = useState<string | null>(null);

  const isAdmin = viewerRole === 'admin';

  useEffect(() => {
    if (!expandedRunId) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setExpandedRunId(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [expandedRunId]);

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
  const totalMatched = totalCount !== null ? totalCount : runs.length;

  return (
    <>
      <div className="page-head">
        <p className="eyebrow">Activity</p>
        <h1>Audit history</h1>
        <p>
          {isAdmin
            ? 'Authorized workspace audit trail and personal workflow history across all members.'
            : 'Verified log of your workflow executions, approvals, and manual support actions.'}
        </p>
      </div>

      <div className="toolbar" style={{ marginBottom: 10 }}>
        <button
          type="button"
          className={`btn ${filters.scope === 'self' ? 'btn-primary' : 'btn-ghost'}`}
          onClick={() => onFiltersChange({ ...filters, scope: 'self', actorId: '' })}
        >
          My activity
        </button>
        {isAdmin && (
          <button
            type="button"
            className={`btn ${filters.scope === 'workspace' ? 'btn-primary' : 'btn-ghost'}`}
            onClick={() => onFiltersChange({ ...filters, scope: 'workspace' })}
          >
            Workspace activity
          </button>
        )}
      </div>

      <div className="toolbar">
        <input
          type="search"
          className="inline-search"
          placeholder="Search objectives, goals, or actors…"
          value={filters.search}
          onChange={(e) => onFiltersChange({ ...filters, search: e.target.value })}
          aria-label="Search activity"
        />
        <select
          value={filters.status}
          onChange={(e) => onFiltersChange({ ...filters, status: e.target.value })}
          aria-label="Filter activity by status"
        >
          <option value="all">All statuses</option>
          <option value="completed">Verified &amp; complete</option>
          <option value="planned">Awaiting approval</option>
          <option value="cancelled">Cancelled</option>
          <option value="blocked">Permission denied</option>
          <option value="failed">Needs attention</option>
        </select>
        <select
          value={filters.source}
          onChange={(e) => onFiltersChange({ ...filters, source: e.target.value as ActivityFilters['source'] })}
          aria-label="Filter activity by source"
        >
          <option value="all">All sources</option>
          <option value="intent">Intent-driven</option>
          <option value="manual">Manual action</option>
        </select>
        {isAdmin && filters.scope === 'workspace' && members.length > 0 && (
          <select
            value={filters.actorId}
            onChange={(e) => onFiltersChange({ ...filters, actorId: e.target.value })}
            aria-label="Filter activity by member"
          >
            <option value="">All members</option>
            {members.map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {m.name} ({m.role})
              </option>
            ))}
          </select>
        )}
        <input
          type="date"
          value={filters.dateFrom}
          onChange={(e) => onFiltersChange({ ...filters, dateFrom: e.target.value })}
          aria-label="Activity start date"
        />
        <input
          type="date"
          value={filters.dateTo}
          onChange={(e) => onFiltersChange({ ...filters, dateTo: e.target.value })}
          aria-label="Activity end date"
        />
        {(filters.search || filters.status !== 'all' || filters.source !== 'all' || filters.actorId || filters.dateFrom || filters.dateTo) && (
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() =>
              onFiltersChange({
                scope: filters.scope,
                status: 'all',
                source: 'all',
                actorId: '',
                search: '',
                dateFrom: '',
                dateTo: '',
              })
            }
          >
            Clear
          </button>
        )}
      </div>

      <div className="table" data-testid="activity-results">
        <table>
          <thead>
            <tr>
              <th>When</th>
              <th>Objective</th>
              <th>Source</th>
              <th>Outcome</th>
              <th>Actor</th>
              <th>Timeline</th>
            </tr>
          </thead>
          <tbody>
            {loading && runs.length === 0 ? (
              <tr>
                <td colSpan={6} className="empty">
                  Loading authorized activity records…
                </td>
              </tr>
            ) : runs.length === 0 ? (
              <tr>
                <td colSpan={6} className="empty">
                  No activity runs match the selected filters.
                </td>
              </tr>
            ) : (
              runs.map((run) => {
                const isManual = run.intent.objective.startsWith('manual_');
                const actorDisplay = run.actor_name || run.actor_email || run.actor_id;
                return (
                  <tr key={run.id} data-testid={`activity-row-${run.id}`} className={expandedRunId === run.id ? 'selected' : undefined}>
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
                    <td>
                      <div>{actorDisplay}</div>
                      {run.actor_role && (
                        <small className="muted mono" style={{ fontSize: 11 }}>
                          {run.actor_role}
                        </small>
                      )}
                    </td>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      <button type="button" className="btn btn-ghost" onClick={() => openRun(run.id)}>
                        {expandedRunId === run.id ? 'Hide timeline' : 'View timeline'}
                      </button>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      <div className="pager">
        <span className="muted">
          Page {page + 1} · showing {runs.length} of {totalMatched.toLocaleString('en-IN')} matching run(s)
        </span>
        <div className="toolbar">
          <button
            type="button"
            className="btn btn-ghost"
            disabled={page === 0 || loading}
            onClick={() => onPageChange(page - 1)}
          >
            Previous
          </button>
          <button
            type="button"
            className="btn btn-ghost"
            disabled={runs.length < 25 || (page + 1) * 25 >= totalMatched || loading}
            onClick={() => onPageChange(page + 1)}
          >
            Next
          </button>
        </div>
      </div>

      {activeRun && (
        <div className="drawer-backdrop" onClick={() => setExpandedRunId(null)}>
          <aside className="drawer" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Execution timeline" data-testid="run-timeline-drawer">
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
              Actor: <b>{activeRun.actor_name || activeRun.actor_email || activeRun.actor_id}</b>
              {activeRun.actor_role ? ` (${activeRun.actor_role})` : ''}
            </p>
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
