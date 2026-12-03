import { useEffect, useMemo, useRef, useState } from 'react';
import { X } from 'lucide-react';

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
  return `${currency === 'INR' ? '₹' : `${currency} `}${(minor / 100).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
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
  const failedCount = transactions.filter((t) => t.status === 'failed').length;
  const succeededCount = transactions.filter((t) => t.status === 'succeeded').length;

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
    <>
      <div className="page-head">
        <p className="eyebrow">Payments</p>
        <h1>Transactions</h1>
        <p>Server-paginated demonstration records. Exact references resolve directly without scanning pages.</p>
      </div>

      <div className="metrics">
        <div className="metric">
          <span>Loaded on page</span>
          <b>{transactions.length}</b>
        </div>
        <div className="metric">
          <span>Settled (page)</span>
          <b>{succeededCount}</b>
        </div>
        <div className="metric">
          <span>Failed (page)</span>
          <b>{failedCount}</b>
        </div>
        <div className="metric">
          <span>Visible now</span>
          <b>{filtered.length}</b>
        </div>
      </div>

      <div className="toolbar">
        <input
          type="search"
          className="inline-search"
          placeholder="Search reference, merchant, failure reason…"
          value={filters.search}
          onChange={(e) => onFiltersChange({ ...filters, search: e.target.value })}
          aria-label="Search transactions"
        />
        <select
          value={filters.status}
          onChange={(e) => onFiltersChange({ ...filters, status: e.target.value as TransactionFilters['status'] })}
          aria-label="Filter transactions by status"
        >
          <option value="all">All statuses</option>
          <option value="failed">Failed</option>
          <option value="succeeded">Succeeded</option>
          <option value="pending">Pending</option>
        </select>
        {(filters.search.trim() !== '' || filters.status !== 'all') && (
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => onFiltersChange({ status: 'all', search: '' })}
          >
            Show all payments
          </button>
        )}
      </div>

      <div className="table">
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
            {filtered.map((tx) => {
              const isSelected = activeTx?.id === tx.id;
              const statusTone = tx.status === 'failed' ? 'rose' : tx.status === 'succeeded' ? 'mint' : 'amber';
              return (
                <tr
                  key={tx.id}
                  ref={isSelected ? selectedRowRef : undefined}
                  data-testid={`tx-row-${tx.reference}`}
                  className={isSelected ? 'selected selected-row hit' : undefined}
                  onClick={() => handleRowClick(tx)}
                >
                  <td>
                    <button type="button" className="row" onClick={() => handleRowClick(tx)}>
                      <span className="mono">{tx.reference}</span>
                    </button>
                  </td>
                  <td>{tx.customer_label}</td>
                  <td className="mono">{formatAmount(tx.amount_minor, tx.currency)}</td>
                  <td>
                    <span className={`pill ${statusTone}`}>{tx.status}</span>
                  </td>
                  <td className="mono muted">{tx.failure_code || '—'}</td>
                  <td>
                    {tx.ticket_id ? (
                      <span className="pill iris">{tx.ticket_status || 'open'}</span>
                    ) : (
                      <span className="muted">None</span>
                    )}
                  </td>
                </tr>
              );
            })}
            {filtered.length === 0 && (
              <tr>
                <td colSpan={6} className="empty">
                  {filters.search ? `No payment matches “${filters.search}”.` : 'No transactions match the current filter.'}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {onPageChange && (
        <div className="pager">
          <span className="muted">
            Page {page + 1} · {transactions.length} record(s) on page (50 per page)
          </span>
          <div className="toolbar">
            <button
              type="button"
              className="btn btn-ghost"
              disabled={page === 0}
              onClick={() => onPageChange(page - 1)}
            >
              Previous
            </button>
            <button
              type="button"
              className="btn btn-ghost"
              disabled={transactions.length < 50}
              onClick={() => onPageChange(page + 1)}
            >
              Next
            </button>
          </div>
        </div>
      )}

      {detailOpen && activeTx && (
        <div className="drawer-backdrop docked" onClick={() => onSelectTransaction(activeTx, false)}>
          <aside
            className="drawer"
            aria-label="Transaction detail"
            data-testid="transaction-detail-panel"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="inspector-head">
              <div>
                <p className="eyebrow">Payment detail</p>
                <h2 style={{ margin: '6px 0 0', fontFamily: 'var(--heading)' }}>{activeTx.reference}</h2>
              </div>
              <button
                type="button"
                className="quiet"
                onClick={() => onSelectTransaction(activeTx, false)}
                aria-label="Close detail"
              >
                <X size={16} />
              </button>
            </div>

            <h3>{formatAmount(activeTx.amount_minor, activeTx.currency)}</h3>
            <span className={`pill ${activeTx.status === 'failed' ? 'rose' : activeTx.status === 'succeeded' ? 'mint' : 'amber'}`}>
              {activeTx.status}
            </span>
            <p className="muted">
              Merchant: {activeTx.customer_label} · {new Date(activeTx.created_at).toLocaleString()}
            </p>
            <p>
              <b>Failure diagnosis:</b>{' '}
              {activeTx.failure_code
                ? `${activeTx.failure_code} — ${activeTx.failure_detail || 'Processor failure.'}`
                : 'No failure recorded.'}
            </p>

            {activeTx.ticket_id ? (
              <div className="metric" data-testid="linked-ticket-box">
                <span className="eyebrow">Linked support ticket</span>
                <p style={{ margin: '6px 0 0' }}>
                  <span className="pill iris">{activeTx.ticket_status || 'open'}</span>{' '}
                  {activeTx.ticket_summary || 'Support ticket exists for this payment.'}
                </p>
              </div>
            ) : canWrite ? (
              <form onSubmit={handleCreateTicket} style={{ display: 'grid', gap: 10 }}>
                <label style={{ display: 'grid', gap: 6 }}>
                  <span className="eyebrow">Create support ticket</span>
                  <input
                    type="text"
                    value={summary}
                    onChange={(e) => setSummary(e.target.value)}
                    placeholder={`Investigate ${activeTx.reference}`}
                  />
                </label>
                {feedback && (
                  <p className={feedback.kind === 'danger' ? 'form-error' : 'inspector-outcome'}>{feedback.text}</p>
                )}
                <button type="submit" className="btn btn-primary" disabled={creating}>
                  {creating ? 'Creating…' : 'Create support ticket'}
                </button>
              </form>
            ) : (
              <p className="muted">Viewer role is read-only; ticket creation requires operator or admin access.</p>
            )}

            <button type="button" className="btn btn-ghost" onClick={() => onInvestigateWithIntent(activeTx)}>
              Investigate in Intent Console
            </button>
          </aside>
        </div>
      )}
    </>
  );
}
