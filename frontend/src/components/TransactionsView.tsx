import { useMemo, useState } from 'react';

import { api } from '../api';
import type { Role, Transaction } from '../types';

interface TransactionsViewProps {
  token: string;
  role: Role;
  transactions: Transaction[];
  onRefresh: () => Promise<void>;
  onInvestigateWithIntent: (tx: Transaction) => void;
}

function formatAmount(minor: number, currency: string): string {
  return `${currency} ${(minor / 100).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
}

export function TransactionsView({
  token,
  role,
  transactions,
  onRefresh,
  onInvestigateWithIntent,
}: TransactionsViewProps) {
  const [statusFilter, setStatusFilter] = useState<'all' | 'failed' | 'succeeded' | 'pending'>('all');
  const [search, setSearch] = useState('');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [summary, setSummary] = useState('');
  const [creating, setCreating] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: 'success' | 'danger'; text: string } | null>(null);

  const filtered = useMemo(() => {
    return transactions.filter((tx) => {
      if (statusFilter !== 'all' && tx.status !== statusFilter) return false;
      if (search.trim()) {
        const q = search.trim().toLowerCase();
        const hay = `${tx.reference} ${tx.customer_label} ${tx.failure_code || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [transactions, statusFilter, search]);

  const selected = useMemo(
    () => transactions.find((t) => t.id === selectedId) ?? null,
    [transactions, selectedId],
  );

  const canWrite = role === 'operator' || role === 'admin';

  function selectTransaction(tx: Transaction) {
    setSelectedId(tx.id);
    setSummary(`Investigate ${tx.reference} (${tx.failure_code || tx.status})`);
    setFeedback(null);
  }

  async function handleCreateTicket(e: React.FormEvent) {
    e.preventDefault();
    if (!selected) return;
    setCreating(true);
    setFeedback(null);
    try {
      const res = await api.createTicket(token, selected.id, summary);
      setFeedback({
        kind: 'success',
        text: `Ticket ${res.ticket.id.slice(0, 8)} created and verified in database.`,
      });
      await onRefresh();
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
      <section className="panel">
        <div className="panel-head">
          <div>
            <p className="eyebrow">MANUAL BASELINE / TRANSACTIONS</p>
            <h2>Synthetic Payment Ledger</h2>
          </div>
          <span className="badge neutral">{filtered.length} shown · synthetic data</span>
        </div>

        <div className="toolbar">
          <div className="filter-pills" role="tablist" aria-label="Filter transactions by status">
            {(['all', 'failed', 'succeeded', 'pending'] as const).map((tab) => (
              <button
                key={tab}
                type="button"
                className={statusFilter === tab ? 'pill active' : 'pill'}
                onClick={() => setStatusFilter(tab)}
              >
                {tab}
              </button>
            ))}
          </div>
          <input
            type="search"
            className="input"
            placeholder="Search reference, merchant, failure code…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label="Search transactions"
          />
        </div>

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Reference</th>
                <th>Merchant (Synthetic)</th>
                <th>Amount</th>
                <th>Status</th>
                <th>Failure Code</th>
                <th>Ticket</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((tx) => (
                <tr
                  key={tx.id}
                  className={tx.id === selectedId ? 'selected-row' : undefined}
                  onClick={() => selectTransaction(tx)}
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
      </section>

      <aside className="panel drawer-panel" aria-label="Transaction detail">
        <p className="eyebrow">TRANSACTION DETAIL</p>
        {!selected ? (
          <p className="muted-copy">Select any row from the ledger to inspect failure details or open a ticket.</p>
        ) : (
          <div className="detail-stack">
            <div className="detail-top">
              <h3 className="mono">{selected.reference}</h3>
              <span className={`badge status-${selected.status}`}>{selected.status}</span>
            </div>
            <p className="muted-copy">{selected.customer_label}</p>
            <dl className="kv-list">
              <div>
                <dt>Amount</dt>
                <dd className="mono">{formatAmount(selected.amount_minor, selected.currency)}</dd>
              </div>
              <div>
                <dt>Failure Code</dt>
                <dd className="mono">{selected.failure_code || 'None'}</dd>
              </div>
              <div>
                <dt>Failure Detail</dt>
                <dd>{selected.failure_detail || 'No failure reported.'}</dd>
              </div>
              <div>
                <dt>Existing Ticket</dt>
                <dd>{selected.ticket_id ? `Present (${selected.ticket_status})` : 'No ticket'}</dd>
              </div>
            </dl>

            <button
              type="button"
              className="btn-secondary"
              onClick={() => onInvestigateWithIntent(selected)}
            >
              Investigate in Intent Studio ↗
            </button>

            <hr className="divider" />

            <h4>Manual Support Ticket</h4>
            {!canWrite && (
              <div className="alert-banner gate">
                Role <strong>{role}</strong> is read-only. Ticket creation is disabled in UI and blocked on server.
              </div>
            )}
            {selected.status !== 'failed' ? (
              <p className="muted-copy">Tickets can only be opened for failed transactions.</p>
            ) : selected.ticket_id ? (
              <div className="alert-banner neutral">
                Ticket already exists for {selected.reference} (duplicate creation blocked).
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
                  value={summary}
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
