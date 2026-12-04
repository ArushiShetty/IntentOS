import { useEffect, useMemo, useState } from 'react';
import { X } from 'lucide-react';

import { api } from '../api';
import { humanFailureReason } from '../lib/status';
import type { Role, Ticket } from '../types';

interface TicketsViewProps {
  role: Role;
  tickets: Ticket[];
  statusFilter: 'all' | 'open' | 'resolved';
  searchQuery?: string;
  page?: number;
  loading?: boolean;
  highlightedTicketIds: string[];
  selectedTicketId?: string | null;
  onFilterChange: (next: 'all' | 'open' | 'resolved') => void;
  onSearchChange?: (next: string) => void;
  onPageChange?: (nextPage: number) => void;
  onTicketUpdated: () => Promise<void>;
  onSelectTicket?: (ticketId: string | null) => void;
  onViewLinkedPayment?: (tk: Ticket) => void;
}

export function TicketsView({
  role,
  tickets,
  statusFilter,
  searchQuery,
  page = 0,
  loading = false,
  highlightedTicketIds,
  selectedTicketId = null,
  onFilterChange,
  onSearchChange,
  onPageChange,
  onTicketUpdated,
  onSelectTicket,
  onViewLinkedPayment,
}: TicketsViewProps) {
  const [localSearch, setLocalSearch] = useState(searchQuery ?? '');
  const [updatingId, setUpdatingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const canWrite = role === 'operator' || role === 'admin';

  const effectiveSearch = searchQuery !== undefined ? searchQuery : localSearch;

  useEffect(() => {
    if (searchQuery !== undefined) {
      setLocalSearch(searchQuery);
    }
  }, [searchQuery]);

  useEffect(() => {
    if (!selectedTicketId) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onSelectTicket?.(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [selectedTicketId, onSelectTicket]);

  const filtered = useMemo(() => {
    return tickets.filter((tk) => {
      if (statusFilter !== 'all' && tk.status !== statusFilter) return false;
      if (effectiveSearch.trim()) {
        const q = effectiveSearch.trim().toLowerCase();
        const hay = `${tk.summary} ${tk.transaction_reference || ''} ${tk.customer_label || ''} ${humanFailureReason(tk.failure_code)}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [tickets, statusFilter, effectiveSearch]);

  const selectedTicket = useMemo(
    () => tickets.find((t) => t.id === selectedTicketId) ?? null,
    [tickets, selectedTicketId],
  );

  function updateSearch(next: string) {
    setLocalSearch(next);
    onSearchChange?.(next);
  }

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
        <p>Track, inspect and resolve support cases linked to workspace payments.</p>
      </div>

      <div className="toolbar">
        <input
          type="search"
          className="inline-search"
          placeholder="Search tickets, references, merchants…"
          value={effectiveSearch}
          onChange={(e) => updateSearch(e.target.value)}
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
        {(effectiveSearch || statusFilter !== 'all' || highlightedTicketIds.length > 0 || selectedTicketId) && (
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => {
              updateSearch('');
              onFilterChange('all');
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

      <div className={`service-split ${selectedTicket ? 'with-detail' : ''}`}>
        <div className="service-main">
          <div className="table" data-testid="support-results">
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
                {loading && filtered.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="empty">
                      Loading support tickets…
                    </td>
                  </tr>
                ) : filtered.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="empty">
                      No support tickets match the current filters.
                    </td>
                  </tr>
                ) : (
                  filtered.map((tk) => {
                    const isHighlighted = highlightedTicketIds.includes(tk.id);
                    const isSelected = selectedTicketId === tk.id;
                    return (
                      <tr
                        key={tk.id}
                        data-testid={`ticket-row-${tk.id}`}
                        className={`${isSelected ? 'selected' : ''} ${isHighlighted ? 'hit highlighted-row' : ''}`.trim() || undefined}
                        onClick={() => onSelectTicket?.(tk.id)}
                      >
                        <td className="cell-wrap">
                          <button
                            type="button"
                            className="row"
                            onClick={(e) => {
                              e.stopPropagation();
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
                        <td className="mono">
                          {new Date(tk.created_at).toLocaleDateString('en-GB', {
                            day: 'numeric',
                            month: 'short',
                            year: 'numeric',
                          })}
                        </td>
                        <td style={{ whiteSpace: 'nowrap' }}>
                          {canWrite ? (
                            <button
                              type="button"
                              className="btn btn-ghost"
                              disabled={updatingId === tk.id}
                              onClick={(e) => {
                                e.stopPropagation();
                                void toggleStatus(tk);
                              }}
                            >
                              {updatingId === tk.id ? 'Updating…' : tk.status === 'open' ? 'Resolve' : 'Reopen'}
                            </button>
                          ) : (
                            <span className="muted">Read-only</span>
                          )}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>

          {onPageChange && (
            <div className="pager">
              <span className="muted">
                Page {page + 1} · showing {filtered.length} ticket(s) (50/page)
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
                  disabled={tickets.length < 50 || loading}
                  onClick={() => onPageChange(page + 1)}
                >
                  Next
                </button>
              </div>
            </div>
          )}
        </div>

        {selectedTicket && (
          <div className="detail-dock-wrap" onClick={() => onSelectTicket?.(null)}>
            <aside
              className="detail-dock drawer"
              role="dialog"
              aria-label="Support ticket detail"
              onClick={(e) => e.stopPropagation()}
              data-testid="ticket-detail-panel"
              data-record-id={selectedTicket.id}
            >
              <div className="inspector-head">
                <div>
                  <p className="eyebrow">Support ticket</p>
                  <h2 style={{ margin: '6px 0 0', fontFamily: 'var(--heading)' }}>
                    {selectedTicket.transaction_reference || 'Support Case'}
                  </h2>
                </div>
                <button className="quiet" type="button" onClick={() => onSelectTicket?.(null)} aria-label="Close">
                  <X size={16} />
                </button>
              </div>
              <p>{selectedTicket.summary}</p>
              <span className={`pill ${selectedTicket.status === 'resolved' ? 'mint' : 'iris'}`}>
                {selectedTicket.status}
              </span>
              {selectedTicket.failure_code && (
                <p style={{ marginTop: 10 }}>
                  <b>Failure reason:</b> {humanFailureReason(selectedTicket.failure_code)}
                </p>
              )}
              <p className="muted">
                Merchant: {selectedTicket.customer_label || 'Workspace record'} · Created{' '}
                {new Date(selectedTicket.created_at).toLocaleString('en-GB', {
                  day: 'numeric',
                  month: 'short',
                  year: 'numeric',
                  hour: '2-digit',
                  minute: '2-digit',
                })}
              </p>
              <div style={{ display: 'grid', gap: 10 }}>
                {canWrite ? (
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={updatingId === selectedTicket.id}
                    onClick={() => void toggleStatus(selectedTicket)}
                  >
                    {selectedTicket.status === 'open' ? 'Resolve ticket' : 'Reopen ticket'}
                  </button>
                ) : (
                  <p className="muted">Viewer role cannot resolve or reopen tickets.</p>
                )}
                {onViewLinkedPayment && selectedTicket.transaction_reference && (
                  <button
                    type="button"
                    className="btn btn-ghost"
                    onClick={() => onViewLinkedPayment(selectedTicket)}
                  >
                    View linked payment ({selectedTicket.transaction_reference})
                  </button>
                )}
              </div>
            </aside>
          </div>
        )}
      </div>
    </>
  );
}
