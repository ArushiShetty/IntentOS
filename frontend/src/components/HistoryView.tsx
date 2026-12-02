import { useState } from 'react';

import { api } from '../api';
import type { RunEvent, RunRecord } from '../types';

interface HistoryViewProps {
  token: string;
  runs: RunRecord[];
}

export function HistoryView({ token, runs }: HistoryViewProps) {
  const [expandedRunId, setExpandedRunId] = useState<string | null>(null);
  const [eventsByRun, setEventsByRun] = useState<Record<string, RunEvent[]>>({});
  const [loadingId, setLoadingId] = useState<string | null>(null);

  async function toggleEvents(runId: string) {
    if (expandedRunId === runId) {
      setExpandedRunId(null);
      return;
    }
    setExpandedRunId(runId);
    if (!eventsByRun[runId]) {
      setLoadingId(runId);
      try {
        const res = await api.getRun(token, runId);
        setEventsByRun((prev) => ({ ...prev, [runId]: res.events }));
      } finally {
        setLoadingId(null);
      }
    }
  }

  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <p className="eyebrow">AUDIT LOG / EXECUTION HISTORY</p>
          <h2>Persisted Workflow Runs</h2>
        </div>
        <span className="badge neutral">{runs.length} runs persisted</span>
      </div>

      {runs.length === 0 ? (
        <p className="muted-copy">No workflow runs recorded yet. Plan or execute a goal in Intent Studio.</p>
      ) : (
        <div className="run-history-list">
          {runs.map((run) => {
            const isOpen = expandedRunId === run.id;
            const events = eventsByRun[run.id] || [];
            return (
              <div key={run.id} className="history-card">
                <div className="history-head">
                  <div>
                    <div className="history-title-row">
                      <span className="mono">{run.id.slice(0, 8)}</span>
                      <span className={`badge status-${run.status}`}>{run.status}</span>
                      <span className="badge neutral">{run.intent.objective}</span>
                    </div>
                    <p className="history-prompt">“{run.intent.raw_text}”</p>
                    <p className="muted-sub">
                      Actor: {run.actor_name || run.actor_email || run.actor_id} · Steps:{' '}
                      {run.plan.steps.length} · Cost: {run.plan.total_cost}
                    </p>
                  </div>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => toggleEvents(run.id)}
                  >
                    {isOpen ? 'Hide audit events' : 'View audit events'}
                  </button>
                </div>

                {isOpen && (
                  <div className="events-box">
                    {loadingId === run.id ? (
                      <p className="muted-copy">Loading events…</p>
                    ) : (
                      <ul className="event-timeline">
                        {events.map((ev) => (
                          <li key={ev.id}>
                            <span className="mono">{ev.action}</span>
                            <span className={`badge status-${ev.status}`}>{ev.status}</span>
                            <code className="event-json">{JSON.stringify(ev.detail)}</code>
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
