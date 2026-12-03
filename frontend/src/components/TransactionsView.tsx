import { useEffect, useMemo, useRef, useState } from 'react';

import { api } from '../api';
import type { Role, Transaction, TransactionFilters } from '../types';

interface TransactionsViewProps {
  role: Role;
  transactions: Transaction[];
  selectedTransaction: Transaction | null;
  detailOpen: boolean;
  filters: TransactionFilters;
  page?: number;
  onPageChange?: (nextPage: number) => void;
  onFiltersChange: (next: TransactionFilters) => void;
  onSelectTransaction: (tx: Transaction | null, openDetail: boolean) => void;
  onTicketCreated: () => Promise<void>;
  onInvestigateWithIntent: (tx: Transaction) => void;
}

function formatAmount(minor: number, currency: string): string {
  return `${currency} ${(minor / 100).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
}

export function TransactionsView({
  role,
  transactions,
  selectedTransaction,
  detailOpen,
  filters,
  page = 0,
  onPageChange,
  onFiltersChange,
  onSelectTransaction,
  onTicketCreated,
  onInvestigateWithIntent,
}: TransactionsViewProps) {
  const [summary, setSummary] = useState('');
  const [creating, setCreating] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: 'success' | 'danger'; text: string } | null>(null);
  const selectedRowRef = useRef<HTMLTableRowElement | null>(null);

  const filtered = useMemo(() => {
    return transactions.filter((tx) => {
      if (filters.status !== 'all' && tx.status !== filters.status) return false;
      if (filters.search.trim()) {
        const q = filters.search.trim().toLowerCase();
        const hay = `${tx.reference} ${tx.customer_label} ${tx.failure_code || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [transactions, filters]);

  const activeTx = useMemo(() => {
    if (!selectedTransaction) return null;
    return transactions.find((t) => t.id === selectedTransaction.id) ?? selectedTransaction;
  }, [transactions, selectedTransaction]);

  useEffect(() => {
    if (activeTx?.id && selectedRowRef.current) {
      selectedRowRef.current.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }
  }, [activeTx?.id]);

  const canWrite = role === 'operator' || role === 'admin';

  function handleRowClick(tx: Transaction) {
    onSelectTransaction(tx, true);
    setSummary(`Investigate ${tx.reference} (${tx.failure_code || tx.status})`);
    setFeedback(null);
  }

  async function handleCreateTicket(e: React.FormEvent) {
    e.preventDefault();
    if (!activeTx) return;
    setCreating(true);
    setFeedback(null);
    try {
      const ticketSummary = summary.trim() || `Investigate ${activeTx.reference} (${activeTx.failure_code || activeTx.status})`;
      await api.createTicket(undefined, activeTx.id, ticketSummary);
      setFeedback({
        kind: 'success',
        text: `Support ticket created and verified for ${activeTx.reference}.`,
      });
      await onTicketCreated();
    } catch (err) {
      setFeedback({
        kind: 'danger',
        text: err instanceof Error ? err.message : 'Ticket creation failed.',
      });
    } finally {
      setCreating(false);
    }
  }

  return (
    <div className="split-layout">
      <section className="panel compact-panel">
        <div className="panel-head">
          <div>
            <p className="eyebrow">PAYMENTS SERVICE</p>
            <h2>Transactions</h2>
          </div>
          <span className="badge neutral">{filtered.length} shown · synthetic records</span>
        </div>

        <div className="toolbar">
          <div className="filter-pills" role="tablist" aria-label="Filter transactions by status">
            {(['all', 'failed', 'succeeded', 'pending'] as const).map((tab) => (
              <button
                key={tab}
                type="button"
                className={filters.status === tab ? 'pill active' : 'pill'}
                onClick={() => onFiltersChange({ ...filters, status: tab })}
              >
                {tab}
              </button>
            ))}
          </div>
          <input
            type="search"
            className="input"
            placeholder="Search reference, merchant, failure reason…"
            value={filters.search}
            onChange={(e) => onFiltersChange({ ...filters, search: e.target.value })}
            aria-label="Search transactions"
          />
          {(filters.search.trim() !== '' || filters.status !== 'all') && (
            <button
              type="button"
              className="btn-ghost small-btn"
              onClick={() => onFiltersChange({ status: 'all', search: '' })}
            >
              Show all payments
            </button>
          )}
        </div>

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Reference</th>
                <th>Merchant</th>
                <th>Amount</th>
                <th>Status</th>
                <th>Failure Reason</th>
                <th>Ticket</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((tx) => (
                <tr
                  key={tx.id}
                  ref={activeTx?.id === tx.id ? selectedRowRef : undefined}
                  data-testid={`tx-row-${tx.reference}`}
                  className={activeTx?.id === tx.id ? 'selected-row' : undefined}
                  onClick={() => handleRowClick(tx)}
                >
                  <td className="mono">{tx.reference}</td>
                  <td>{tx.customer_label}</td>
                  <td className="mono">{formatAmount(tx.amount_minor, tx.currency)}</td>
                  <td>
                    <span className={`badge status-${tx.status}`}>{tx.status}</span>
                  </td>
                  <td className="mono muted">{tx.failure_code || '—'}</td>
                  <td>
                    {tx.ticket_id ? (
                      <span className="badge status-open">{tx.ticket_status || 'open'}</span>
                    ) : (
                      <span className="muted-copy">None</span>
                    )}
                  </td>
                </tr>
              ))}
              {filtered.length === 0 && (
                <tr>
                  <td colSpan={6} className="empty-cell">
                    No transactions match the current filter.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        {onPageChange && (
          <div className="toolbar" style={{ marginTop: '0.75rem', justifyContent: 'space-between' }}>
            <span className="muted-copy">
              Page {page + 1} · {transactions.length} record(s) loaded (50/page)
            </span>
            <div style={{ display: 'flex', gap: '0.5rem' }}>
              <button
                type="button"
                className="btn-ghost small-btn"
                disabled={page === 0}
                onClick={() => onPageChange(page - 1)}
              >
                Previous
              </button>
              <button
                type="button"
                className="btn-ghost small-btn"
                disabled={transactions.length < 50}
                onClick={() => onPageChange(page + 1)}
              >
                Next
              </button>
            </div>
          </div>
        )}
      </section>

      <aside
        className="panel compact-panel drawer-panel"
        aria-label="Transaction detail"
        data-testid="transaction-detail-panel"
      >
        <div className="panel-head" style={{ marginBottom: 10 }}>
          <p className="eyebrow">PAYMENT DETAIL</p>
          {detailOpen && activeTx && (
            <button
              type="button"
              className="btn-link"
              onClick={() => onSelectTransaction(activeTx, false)}
            >
              Close
            </button>
          )}
        </div>

        {!detailOpen || !activeTx ? (
          <p className="muted-copy">Select any row to inspect failure details or create a support ticket.</p>
        ) : (
          <div className="detail-stack">
            <div className="detail-top">
              <h3 className="mono">{activeTx.reference}</h3>
              <span className={`badge status-${activeTx.status}`}>{activeTx.status}</span>
            </div>
            <p className="muted-copy">{activeTx.customer_label}</p>
            <dl className="kv-list">
              <div>
                <dt>Amount</dt>
                <dd className="mono">{formatAmount(activeTx.amount_minor, activeTx.currency)}</dd>
              </div>
              <div>
                <dt>Failure Reason</dt>
                <dd className="mono">{activeTx.failure_code || 'None'}</dd>
              </div>
              <div>
                <dt>Failure Detail</dt>
                <dd>{activeTx.failure_detail || 'No failure reported.'}</dd>
              </div>
              <div>
                <dt>Related Support Ticket</dt>
                <dd>
                  {activeTx.ticket_id
                    ? `${activeTx.ticket_status || 'open'}${activeTx.ticket_summary ? ` — ${activeTx.ticket_summary}` : ''}`
                    : 'No support ticket opened yet'}
                </dd>
              </div>
            </dl>

            <button
              type="button"
              className="btn-secondary"
              onClick={() => onInvestigateWithIntent(activeTx)}
            >
              Open in Intent Studio ↗
            </button>

            <hr className="divider" />

            <h4>Create Support Ticket</h4>
            {!canWrite && (
              <div className="alert-banner gate">
                Your <strong>{role}</strong> role is read-only. Ticket creation is restricted to operators and admins.
              </div>
            )}
            {activeTx.status !== 'failed' ? (
              <p className="muted-copy">Tickets can only be opened for failed transactions.</p>
            ) : activeTx.ticket_id ? (
              <div className="alert-banner neutral">
                A support ticket already exists for {activeTx.reference}.
              </div>
            ) : (
              <form onSubmit={handleCreateTicket} className="stack-form">
                <label className="field-label" htmlFor="ticket-summary">
                  Ticket summary
                </label>
                <textarea
                  id="ticket-summary"
                  className="input"
                  rows={3}
                  value={summary || `Investigate ${activeTx.reference} (${activeTx.failure_code || activeTx.status})`}
                  onChange={(e) => setSummary(e.target.value)}
                  disabled={!canWrite || creating}
                  required
                />
                <button type="submit" className="btn-primary" disabled={!canWrite || creating}>
                  {creating ? 'Creating & verifying…' : 'Create Support Ticket'}
                </button>
              </form>
            )}

            {feedback && (
              <div className={`alert-banner ${feedback.kind}`} role="status">
                {feedback.text}
              </div>
            )}
          </div>
        )}
      </aside>
    </div>
  );
}
