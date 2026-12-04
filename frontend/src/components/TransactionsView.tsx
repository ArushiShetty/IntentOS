import { useEffect, useMemo, useRef, useState } from 'react';
import { X } from 'lucide-react';

import { api } from '../api';
import { humanFailureReason } from '../lib/status';
import type { Role, Transaction, TransactionFilters } from '../types';

interface TransactionsViewProps {
  role: Role;
  transactions: Transaction[];
  totalCount?: number | null;
  selectedTransaction: Transaction | null;
  detailOpen: boolean;
  filters: TransactionFilters;
  page?: number;
  loading?: boolean;
  error?: string | null;
  onPageChange?: (nextPage: number) => void;
  onFiltersChange: (next: TransactionFilters) => void;
  onSelectTransaction: (tx: Transaction | null, openDetail: boolean) => void;
  onTicketCreated: () => Promise<void>;
  onInvestigateWithIntent: (tx: Transaction) => void;
  onOpenLinkedTicket?: (tx: Transaction) => void;
}

function formatAmount(minor: number, currency: string): string {
  return `${currency === 'INR' ? '₹' : `${currency} `}${(minor / 100).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
}

function formatInclusiveEndDate(iso: string): string {
  const datePart = iso.slice(0, 10);
  const dt = new Date(`${datePart}T00:00:00Z`);
  if (Number.isNaN(dt.getTime())) return datePart;
  dt.setUTCDate(dt.getUTCDate() - 1);
  return dt.toISOString().slice(0, 10);
}

export function TransactionsView({
  role,
  transactions,
  totalCount = null,
  selectedTransaction,
  detailOpen,
  filters,
  page = 0,
  loading = false,
  error = null,
  onPageChange,
  onFiltersChange,
  onSelectTransaction,
  onTicketCreated,
  onInvestigateWithIntent,
  onOpenLinkedTicket,
}: TransactionsViewProps) {
  const [summary, setSummary] = useState('');
  const [creating, setCreating] = useState(false);
  const [feedback, setFeedback] = useState<{ txId: string; kind: 'success' | 'danger'; text: string } | null>(null);
  const selectedRowRef = useRef<HTMLTableRowElement | null>(null);
  const closeDrawerRef = useRef<HTMLButtonElement | null>(null);
  const activeTxIdRef = useRef<string | null>(null);

  const filtered = useMemo(() => {
    const minMinor = filters.minAmountInr?.trim() ? Math.round(Number(filters.minAmountInr) * 100) : null;
    return transactions.filter((tx) => {
      if (filters.status !== 'all' && tx.status !== filters.status) return false;
      if (minMinor !== null && !Number.isNaN(minMinor) && tx.amount_minor < minMinor) return false;
      if (filters.search.trim()) {
        const q = filters.search.trim().toLowerCase();
        const hay = `${tx.reference} ${tx.customer_label} ${tx.failure_code || ''} ${humanFailureReason(tx.failure_code)}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [transactions, filters]);

  const activeTx = useMemo(() => {
    if (!selectedTransaction) return null;
    return transactions.find((t) => t.id === selectedTransaction.id) ?? selectedTransaction;
  }, [transactions, selectedTransaction]);

  // Keep form input, feedback banner, and active-id ref strictly synchronized with selected payment
  useEffect(() => {
    activeTxIdRef.current = activeTx?.id ?? null;
    setFeedback(null);
    setCreating(false);
    if (activeTx) {
      setSummary(`Investigate ${activeTx.reference} (${humanFailureReason(activeTx.failure_code)})`);
    } else {
      setSummary('');
    }
  }, [activeTx?.id, activeTx?.ticket_id]);

  useEffect(() => {
    if (activeTx?.id && selectedRowRef.current) {
      const reduced = typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      selectedRowRef.current.scrollIntoView({ block: 'nearest', behavior: reduced ? 'auto' : 'smooth' });
    }
  }, [activeTx?.id]);

  // Focus & Escape key management for Payment Detail drawer
  useEffect(() => {
    if (!detailOpen || !activeTx) return;
    closeDrawerRef.current?.focus();
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onSelectTransaction(activeTx, false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [detailOpen, activeTx, onSelectTransaction]);

  const canWrite = role === 'operator' || role === 'admin';
  const failedCount = filtered.filter((t) => t.status === 'failed').length;
  const succeededCount = filtered.filter((t) => t.status === 'succeeded').length;
  const isExactLookup = /^PAY-[A-Z0-9]+-\d+$/i.test(filters.search.trim());
  const effectiveMatchedCount =
    totalCount !== null && !isExactLookup ? totalCount : filtered.length;
  const hasFilters =
    filters.search.trim() !== '' ||
    filters.status !== 'all' ||
    Boolean(filters.minAmountInr?.trim()) ||
    Boolean(filters.dateFrom) ||
    Boolean(filters.dateTo);

  function handleRowClick(tx: Transaction) {
    onSelectTransaction(tx, true);
  }

  async function handleCreateTicket(e: React.FormEvent) {
    e.preventDefault();
    if (!activeTx || creating) return;
    const targetTxId = activeTx.id;
    const targetTxRef = activeTx.reference;
    const targetReason = humanFailureReason(activeTx.failure_code);
    setCreating(true);
    setFeedback(null);
    try {
      const ticketSummary = summary.trim() || `Investigate ${targetTxRef} (${targetReason})`;
      await api.createTicket(undefined, targetTxId, ticketSummary);
      if (activeTxIdRef.current === targetTxId) {
        setFeedback({
          txId: targetTxId,
          kind: 'success',
          text: `Support ticket created and verified for ${targetTxRef}.`,
        });
      }
      await onTicketCreated();
    } catch (err) {
      if (activeTxIdRef.current === targetTxId) {
        setFeedback({
          txId: targetTxId,
          kind: 'danger',
          text: err instanceof Error ? err.message : 'Ticket creation failed.',
        });
      }
    } finally {
      if (activeTxIdRef.current === targetTxId) {
        setCreating(false);
      }
    }
  }

  return (
    <>
      <div className="page-head">
        <p className="eyebrow">Payments</p>
        <h1>Transactions</h1>
        <p>Search, investigate and manage workspace payments.</p>
      </div>

      <div className="metrics" data-testid="payments-metrics">
        <div className="metric">
          <span>Visible now</span>
          <b>{filtered.length}</b>
        </div>
        <div className="metric">
          <span>{isExactLookup ? 'Exact match' : 'Total matching'}</span>
          <b>{effectiveMatchedCount.toLocaleString('en-IN')}</b>
        </div>
        <div className="metric">
          <span>Settled (shown)</span>
          <b>{succeededCount}</b>
        </div>
        <div className="metric">
          <span>Failed (shown)</span>
          <b>{failedCount}</b>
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
        {filters.minAmountInr?.trim() && (
          <span className="pill iris">Min ₹{Number(filters.minAmountInr).toLocaleString('en-IN')}</span>
        )}
        {filters.dateFrom && filters.dateTo ? (
          <span className="pill slate" data-testid="tx-date-range-pill">
            {filters.dateFrom.slice(0, 10)} to {formatInclusiveEndDate(filters.dateTo)}
          </span>
        ) : filters.dateFrom ? (
          <span className="pill slate" data-testid="tx-date-range-pill">
            From {filters.dateFrom.slice(0, 10)}
          </span>
        ) : filters.dateTo ? (
          <span className="pill slate" data-testid="tx-date-range-pill">
            Before {filters.dateTo.slice(0, 10)}
          </span>
        ) : null}
        {hasFilters && (
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => onFiltersChange({ status: 'all', search: '', minAmountInr: '', dateFrom: '', dateTo: '' })}
          >
            Show all payments
          </button>
        )}
      </div>

      {error && (
        <div className="form-error" role="alert" style={{ marginBottom: 12 }}>
          {error}
        </div>
      )}

      <div className={`service-split payment-split ${detailOpen && activeTx ? 'with-detail' : ''}`}>
        <div className="service-main">
          <div className="table" data-testid="payments-results">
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
                {loading && filtered.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="empty">
                      Loading authorized transactions…
                    </td>
                  </tr>
                ) : filtered.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="empty">
                      {filters.search ? `No payment matches “${filters.search}”.` : 'No transactions match the current filter.'}
                    </td>
                  </tr>
                ) : (
                  filtered.map((tx) => {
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
                        <td>{humanFailureReason(tx.failure_code)}</td>
                        <td>
                          {tx.ticket_id ? (
                            <span className="pill iris">{tx.ticket_status || 'open'}</span>
                          ) : (
                            <span className="muted">None</span>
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
                {isExactLookup
                  ? `Exact reference lookup (${filtered.length} matching) · pagination paused`
                  : `Page ${page + 1} · showing ${filtered.length} of ${effectiveMatchedCount.toLocaleString('en-IN')} matching record(s) (50/page)`}
              </span>
              <div className="toolbar">
                <button
                  type="button"
                  className="btn btn-ghost"
                  disabled={isExactLookup || page === 0 || loading}
                  onClick={() => onPageChange(page - 1)}
                >
                  Previous
                </button>
                <button
                  type="button"
                  className="btn btn-ghost"
                  disabled={isExactLookup || transactions.length < 50 || loading}
                  onClick={() => onPageChange(page + 1)}
                >
                  Next
                </button>
              </div>
            </div>
          )}
        </div>

        {detailOpen && activeTx && (
          <div className="detail-dock-wrap payment-detail-wrap" onClick={() => onSelectTransaction(activeTx, false)}>
            <aside
              className="detail-dock drawer payment-detail"
              role="dialog"
              aria-label="Transaction detail"
              data-testid="transaction-detail-panel"
              data-record-reference={activeTx.reference}
              onClick={(e) => e.stopPropagation()}
            >
              <div className="inspector-head">
                <div>
                  <p className="eyebrow">Payment detail</p>
                  <h2 style={{ margin: '6px 0 0', fontFamily: 'var(--heading)' }}>{activeTx.reference}</h2>
                </div>
                <button
                  ref={closeDrawerRef}
                  type="button"
                  className="quiet"
                  onClick={() => onSelectTransaction(activeTx, false)}
                  aria-label="Close detail"
                >
                  <X size={16} />
                </button>
              </div>

              <div className="payment-detail-amount">
                <h3>{formatAmount(activeTx.amount_minor, activeTx.currency)}</h3>
                <span className={`pill ${activeTx.status === 'failed' ? 'rose' : activeTx.status === 'succeeded' ? 'mint' : 'amber'}`}>
                  {activeTx.status}
                </span>
              </div>
              <p className="muted">
                Merchant: {activeTx.customer_label} · {new Date(activeTx.created_at).toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })}
              </p>
              <p>
                <b>Failure diagnosis:</b>{' '}
                {activeTx.failure_code
                  ? `${humanFailureReason(activeTx.failure_code)} — ${activeTx.failure_detail || 'Processor failure.'}`
                  : 'No failure recorded.'}
              </p>
              {activeTx.failure_code && (
                <p className="muted mono" style={{ fontSize: 12 }}>
                  Code: {activeTx.failure_code}
                </p>
              )}

              {activeTx.ticket_id ? (
                <div className="metric payment-linked-ticket" data-testid="linked-ticket-box">
                  <span className="eyebrow">Linked support case</span>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
                    <span className={`pill ${activeTx.status === 'failed' ? 'rose' : activeTx.status === 'succeeded' ? 'mint' : 'amber'}`}>
                      Payment: {activeTx.status}
                    </span>
                    <span className={`pill ${activeTx.ticket_status === 'resolved' ? 'mint' : 'iris'}`}>
                      Support case: {activeTx.ticket_status || 'open'}
                    </span>
                  </div>
                  <p style={{ margin: 0 }}>
                    {activeTx.ticket_summary || 'Support ticket exists for this payment.'}
                  </p>
                  {activeTx.status === 'failed' && activeTx.ticket_status === 'resolved' && (
                    <p className="muted" style={{ margin: 0, fontSize: 12.5 }}>
                      Support investigation is complete while the historical payment record remains failed.
                    </p>
                  )}
                  {onOpenLinkedTicket && (
                    <button type="button" className="btn btn-ghost" onClick={() => onOpenLinkedTicket(activeTx)}>
                      Open ticket in Support
                    </button>
                  )}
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
                  {feedback && feedback.txId === activeTx.id && (
                    <p className={feedback.kind === 'danger' ? 'form-error' : 'inspector-outcome'}>{feedback.text}</p>
                  )}
                  <button type="submit" className="btn btn-primary" disabled={creating}>
                    {creating ? 'Creating…' : 'Create support ticket'}
                  </button>
                </form>
              ) : (
                <p className="muted">Viewer role is read-only; ticket creation requires operator or admin access.</p>
              )}

              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => onInvestigateWithIntent(activeTx)}
              >
                Investigate in Intent Console
              </button>
            </aside>
          </div>
        )}
      </div>
    </>
  );
}
