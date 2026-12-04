import { useMemo, useState } from 'react';
import { X } from 'lucide-react';

import { api } from '../api';
import { humanFailureReason } from '../lib/status';
import type { Role, Ticket } from '../types';

interface TicketsViewProps {
  role: Role;
  tickets: Ticket[];
  statusFilter: 'all' | 'open' | 'resolved';
  highlightedTicketIds: string[];
  onFilterChange: (next: 'all' | 'open' | 'resolved') => void;
  onTicketUpdated: () => Promise<void>;
  onSelectTicket?: (ticketId: string | null) => void;
}

export function TicketsView({
  role,
  tickets,
  statusFilter,
  highlightedTicketIds,
  onFilterChange,
  onTicketUpdated,
  onSelectTicket,
}: TicketsViewProps) {
  const [search, setSearch] = useState('');
  const [updatingId, setUpdatingId] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const canWrite = role === 'operator' || role === 'admin';

  const filtered = useMemo(() => {
    return tickets.filter((tk) => {
      if (statusFilter !== 'all' && tk.status !== statusFilter) return false;
      if (search.trim()) {
        const q = search.trim().toLowerCase();
        const hay = `${tk.summary} ${tk.transaction_reference || ''} ${tk.customer_label || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [tickets, statusFilter, search]);

  const selectedTicket = useMemo(
    () => tickets.find((t) => t.id === selectedId) ?? null,
    [tickets, selectedId],
  );

  async function toggleStatus(tk: Ticket) {
    if (!canWrite) return;
    setUpdatingId(tk.id);
    setError(null);
    try {
      const nextStatus = tk.status === 'open' ? 'resolved' : 'open';
      await api.updateTicketStatus(tk.id, nextStatus);
      await onTicketUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to update ticket.');
    } finally {
      setUpdatingId(null);
    }
  }

  return (
    <>
      <div className="page-head">
        <p className="eyebrow">Support</p>
        <h1>Tickets</h1>
        <p>Open and resolved support cases linked to payment records. Newly created tickets are highlighted below.</p>
      </div>

      <div className="toolbar">
        <input
          type="search"
          className="inline-search"
          placeholder="Search tickets, references, merchants…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          aria-label="Search tickets"
        />
        {(['all', 'open', 'resolved'] as const).map((st) => (
          <button
            key={st}
            type="button"
            className={`btn btn-ghost ${statusFilter === st ? 'btn-primary' : ''}`}
            onClick={() => onFilterChange(st)}
          >
            {st.charAt(0).toUpperCase() + st.slice(1)}
          </button>
        ))}
        {(search || statusFilter !== 'all' || highlightedTicketIds.length > 0) && (
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => {
              setSearch('');
              onFilterChange('all');
              setSelectedId(null);
              onSelectTicket?.(null);
            }}
          >
            Clear
          </button>
        )}
      </div>

      {error && (
        <div className="form-error" role="alert" style={{ marginBottom: 12 }}>
          {error}
        </div>
      )}

      <div className="table">
        <table>
          <thead>
            <tr>
              <th>Summary</th>
              <th>Payment</th>
              <th>Merchant</th>
              <th>Status</th>
              <th>Created</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((tk) => {
              const isHighlighted = highlightedTicketIds.includes(tk.id);
              const isSelected = selectedId === tk.id;
              return (
                <tr
                  key={tk.id}
                  data-testid={`ticket-row-${tk.id}`}
                  className={`${isSelected ? 'selected' : ''} ${isHighlighted ? 'hit highlighted-row' : ''}`.trim() || undefined}
                >
                  <td className="cell-wrap">
                    <button
                      type="button"
                      className="row"
                      onClick={() => {
                        setSelectedId(tk.id);
                        onSelectTicket?.(tk.id);
                      }}
                    >
                      <b>{tk.summary}</b>
                      {tk.failure_code && (
                        <div className="muted" style={{ fontSize: 12 }}>
                          {humanFailureReason(tk.failure_code)}
                        </div>
                      )}
                    </button>
                  </td>
                  <td className="mono">{tk.transaction_reference || '—'}</td>
                  <td>{tk.customer_label || '—'}</td>
                  <td>
                    <span className={`pill ${tk.status === 'resolved' ? 'mint' : 'iris'}`}>{tk.status}</span>
                  </td>
                  <td className="mono">{new Date(tk.created_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })}</td>
                  <td style={{ whiteSpace: 'nowrap' }}>
                    {canWrite ? (
                      <button
                        type="button"
                        className="btn btn-ghost"
                        disabled={updatingId === tk.id}
                        onClick={() => toggleStatus(tk)}
                      >
                        {updatingId === tk.id ? 'Updating…' : tk.status === 'open' ? 'Resolve' : 'Reopen'}
                      </button>
                    ) : (
                      <span className="muted">Read-only</span>
                    )}
                  </td>
                </tr>
              );
            })}
            {filtered.length === 0 && (
              <tr>
                <td colSpan={6} className="empty">
                  No support tickets match the current filters.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {selectedTicket && (
        <div className="drawer-backdrop" onClick={() => setSelectedId(null)}>
          <aside className="drawer" onClick={(e) => e.stopPropagation()} data-testid="ticket-detail-panel">
            <div className="inspector-head">
              <div>
                <p className="eyebrow">Support ticket</p>
                <h2 style={{ margin: '6px 0 0', fontFamily: 'var(--heading)' }}>
                  {selectedTicket.transaction_reference || 'Support Case'}
                </h2>
              </div>
              <button className="quiet" type="button" onClick={() => setSelectedId(null)} aria-label="Close">
                <X size={16} />
              </button>
            </div>
            <p>{selectedTicket.summary}</p>
            <span className={`pill ${selectedTicket.status === 'resolved' ? 'mint' : 'iris'}`}>
              {selectedTicket.status}
            </span>
            <p className="muted">
              Merchant: {selectedTicket.customer_label || 'Workspace record'} · Created{' '}
              {new Date(selectedTicket.created_at).toLocaleString()}
            </p>
            {canWrite ? (
              <button
                type="button"
                className="btn btn-primary"
                disabled={updatingId === selectedTicket.id}
                onClick={() => toggleStatus(selectedTicket)}
              >
                {selectedTicket.status === 'open' ? 'Resolve ticket' : 'Reopen ticket'}
              </button>
            ) : (
              <p className="muted">Viewer role cannot resolve or reopen tickets.</p>
            )}
          </aside>
        </div>
      )}
    </>
  );
}
