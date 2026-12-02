import { useMemo, useState } from 'react';

import { api } from '../api';
import type { Role, Ticket } from '../types';

interface TicketsViewProps {
  role: Role;
  tickets: Ticket[];
  statusFilter: 'all' | 'open' | 'resolved';
  highlightedTicketIds: string[];
  onFilterChange: (next: 'all' | 'open' | 'resolved') => void;
  onTicketUpdated: () => Promise<void>;
}

export function TicketsView({
  role,
  tickets,
  statusFilter,
  highlightedTicketIds,
  onFilterChange,
  onTicketUpdated,
}: TicketsViewProps) {
  const [search, setSearch] = useState('');
  const [updatingId, setUpdatingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const canWrite = role === 'operator' || role === 'admin';

  const filtered = useMemo(() => {
    return tickets.filter((tk) => {
      if (statusFilter !== 'all' && tk.status !== statusFilter) return false;
      if (search.trim()) {
        const q = search.trim().toLowerCase();
        const hay = `${tk.transaction_reference || ''} ${tk.summary} ${tk.failure_code || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [tickets, statusFilter, search]);

  async function toggleStatus(tk: Ticket) {
    if (!canWrite || updatingId) return;
    setUpdatingId(tk.id);
    setError(null);
    try {
      const next = tk.status === 'open' ? 'resolved' : 'open';
      await api.updateTicketStatus(tk.id, next);
      await onTicketUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to update ticket.');
    } finally {
      setUpdatingId(null);
    }
  }

  return (
    <section className="panel compact-panel" data-testid="support-view">
      <div className="panel-head">
        <div>
          <p className="eyebrow">CUSTOMER SUPPORT SERVICE</p>
          <h2>Support Tickets</h2>
        </div>
        <span className="badge neutral">{filtered.length} shown</span>
      </div>

      <div className="toolbar">
        <div className="filter-pills">
          {(['all', 'open', 'resolved'] as const).map((st) => (
            <button
              key={st}
              type="button"
              className={statusFilter === st ? 'pill active' : 'pill'}
              onClick={() => onFilterChange(st)}
            >
              {st}
            </button>
          ))}
        </div>
        <input
          type="search"
          className="input"
          placeholder="Search payment ref, summary, failure…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>

      {error && (
        <div className="alert-banner danger" role="alert">
          {error}
        </div>
      )}

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Payment Ref</th>
              <th>Merchant</th>
              <th>Failure Code</th>
              <th>Summary</th>
              <th>Status</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((tk) => {
              const isNew = highlightedTicketIds.includes(tk.id);
              return (
                <tr key={tk.id} className={isNew ? 'selected-row' : undefined}>
                  <td className="mono">
                    {tk.transaction_reference || tk.transaction_id.slice(0, 8)}
                    {isNew && <span className="badge status-completed" style={{ marginLeft: 6 }}>new</span>}
                  </td>
                  <td>{tk.customer_label || '—'}</td>
                  <td className="mono muted">{tk.failure_code || '—'}</td>
                  <td>{tk.summary}</td>
                  <td>
                    <span className={`badge status-${tk.status}`}>{tk.status}</span>
                  </td>
                  <td>
                    <button
                      type="button"
                      className="btn-secondary"
                      disabled={!canWrite || updatingId === tk.id}
                      onClick={() => void toggleStatus(tk)}
                    >
                      {tk.status === 'open' ? 'Resolve' : 'Reopen'}
                    </button>
                  </td>
                </tr>
              );
            })}
            {filtered.length === 0 && (
              <tr>
                <td colSpan={6} className="empty-cell">
                  No support tickets match the current filter.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
