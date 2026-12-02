import { useCallback, useEffect, useState } from 'react';
import { motion, useReducedMotion } from 'motion/react';

import { api } from './api';
import { AuthGate } from './components/AuthGate';
import { BrandMark } from './components/BrandMark';
import { HistoryView } from './components/HistoryView';
import { IntentCanvas } from './components/IntentCanvas';
import { TicketsView } from './components/TicketsView';
import { TransactionsView } from './components/TransactionsView';
import type { NavTab, RunRecord, SessionUser, Ticket, Transaction } from './types';

const TOKEN_STORAGE_KEY = 'intentos_dev_token';

const NAV_ITEMS: { id: NavTab; label: string }[] = [
  { id: 'overview', label: 'Overview' },
  { id: 'intent', label: 'Intent Studio' },
  { id: 'transactions', label: 'Transactions' },
  { id: 'tickets', label: 'Tickets' },
  { id: 'history', label: 'History' },
];

export function App() {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem(TOKEN_STORAGE_KEY));
  const [session, setSession] = useState<SessionUser | null>(null);
  const [activeTab, setActiveTab] = useState<NavTab>('overview');
  const [transactions, setTransactions] = useState<Transaction[]>([]);
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [runs, setRuns] = useState<RunRecord[]>([]);
  const [contextTx, setContextTx] = useState<Transaction | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const shouldReduceMotion = useReducedMotion();

  const loadWorkspaceData = useCallback(async (activeToken: string) => {
    setLoading(true);
    setError(null);
    try {
      const [me, txRes, tkRes, runRes] = await Promise.all([
        api.getMe(activeToken),
        api.listTransactions(activeToken),
        api.listTickets(activeToken),
        api.listRuns(activeToken),
      ]);
      setSession(me);
      setTransactions(txRes.items);
      setTickets(tkRes.items);
      setRuns(runRes.items);
    } catch (err) {
      localStorage.removeItem(TOKEN_STORAGE_KEY);
      setToken(null);
      setSession(null);
      setError(err instanceof Error ? err.message : 'Session expired');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (token) {
      void loadWorkspaceData(token);
    }
  }, [token, loadWorkspaceData]);

  function handleAuthenticated(newToken: string) {
    localStorage.setItem(TOKEN_STORAGE_KEY, newToken);
    setToken(newToken);
  }

  function handleSignOut() {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    setToken(null);
    setSession(null);
    setTransactions([]);
    setTickets([]);
    setRuns([]);
    setContextTx(null);
  }

  function handleInvestigateWithIntent(tx: Transaction) {
    setContextTx(tx);
    setActiveTab('intent');
  }

  if (!token || !session) {
    return (
      <>
        {error && (
          <div className="top-alert" role="alert">
            {error}
          </div>
        )}
        <AuthGate onAuthenticated={handleAuthenticated} />
      </>
    );
  }

  const failedTxs = transactions.filter((t) => t.status === 'failed');
  const unresolvedFailed = failedTxs.filter((t) => !t.ticket_id);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-left">
          <a
            href="#overview"
            className="brand"
            onClick={(e) => {
              e.preventDefault();
              setActiveTab('overview');
            }}
          >
            <BrandMark variant="flat" size={28} />
            <span>IntentOS</span>
          </a>

          <nav className="main-nav" aria-label="Main navigation">
            {NAV_ITEMS.map((item) => (
              <button
                key={item.id}
                type="button"
                className={activeTab === item.id ? 'nav-btn active' : 'nav-btn'}
                onClick={() => setActiveTab(item.id)}
              >
                {item.label}
              </button>
            ))}
          </nav>
        </div>

        <div className="topbar-right">
          <div className="user-pill">
            <span className="user-name">{session.name}</span>
            <span className={`badge role-${session.role}`}>{session.role}</span>
            <span className="muted-sub">{session.workspace_name}</span>
          </div>
          <button type="button" className="btn-secondary" onClick={handleSignOut}>
            Switch account
          </button>
        </div>
      </header>

      <main className="main-wrap">
        {loading && <p className="muted-copy">Refreshing workspace state…</p>}

        {activeTab === 'overview' && (
          <div className="overview-stack">
            <section className="hero-panel">
              <div>
                <p className="eyebrow">SNH-WD-05 · OBSIDIAN IRIS CHROME</p>
                <h1>
                  Your goals.
                  <br />
                  Not menus.
                </h1>
                <p className="lead">
                  Intent-native payment operations powered by structured intent extraction, deterministic
                  shortest-path planning, approval gates, and independent DB verification.
                </p>
                <div className="action-bar">
                  <button type="button" className="btn-primary" onClick={() => setActiveTab('intent')}>
                    Open Intent Studio ↗
                  </button>
                  <button type="button" className="btn-secondary" onClick={() => setActiveTab('transactions')}>
                    Inspect Transactions ({failedTxs.length} failed)
                  </button>
                </div>
              </div>

              <motion.div
                className="hero-mark-wrap"
                animate={shouldReduceMotion ? {} : { y: [0, -6, 0] }}
                transition={{ duration: 6, repeat: Infinity, ease: 'easeInOut' }}
              >
                <BrandMark variant="chrome" size={180} />
              </motion.div>
            </section>

            <section className="metrics-grid" aria-label="Workspace metrics">
              <div className="metric-card">
                <span className="eyebrow">TOTAL TRANSACTIONS</span>
                <strong className="metric-val">{transactions.length}</strong>
                <span className="muted-sub">Synthetic workspace ledger</span>
              </div>
              <div className="metric-card">
                <span className="eyebrow">FAILED PAYMENTS</span>
                <strong className="metric-val danger-text">{failedTxs.length}</strong>
                <span className="muted-sub">{unresolvedFailed.length} without support ticket</span>
              </div>
              <div className="metric-card">
                <span className="eyebrow">SUPPORT TICKETS</span>
                <strong className="metric-val">{tickets.length}</strong>
                <span className="muted-sub">Unique per transaction</span>
              </div>
              <div className="metric-card">
                <span className="eyebrow">PERSISTED RUNS</span>
                <strong className="metric-val">{runs.length}</strong>
                <span className="muted-sub">Auth mode: {session.auth_mode}</span>
              </div>
            </section>
          </div>
        )}

        {activeTab === 'intent' && (
          <IntentCanvas
            token={token}
            role={session.role}
            contextTx={contextTx}
            onClearContextTx={() => setContextTx(null)}
            onDataMutated={() => loadWorkspaceData(token)}
          />
        )}

        {activeTab === 'transactions' && (
          <TransactionsView
            token={token}
            role={session.role}
            transactions={transactions}
            onRefresh={() => loadWorkspaceData(token)}
            onInvestigateWithIntent={handleInvestigateWithIntent}
          />
        )}

        {activeTab === 'tickets' && <TicketsView tickets={tickets} />}

        {activeTab === 'history' && <HistoryView token={token} runs={runs} />}
      </main>
    </div>
  );
}
