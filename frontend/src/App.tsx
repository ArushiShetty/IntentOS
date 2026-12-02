import { useCallback, useEffect, useState } from 'react';

import { api } from './api';
import { clearStoredSession, getValidAccessToken, loadStoredSession } from './authSession';
import { AuthGate } from './components/AuthGate';
import { BrandMark } from './components/BrandMark';
import { GlobalIntentBar } from './components/GlobalIntentBar';
import { HistoryView } from './components/HistoryView';
import { IntentCanvas } from './components/IntentCanvas';
import { LandingPage } from './components/LandingPage';
import { TicketsView } from './components/TicketsView';
import { TransactionsView } from './components/TransactionsView';
import type { NavTab, RunEvent, RunRecord, SessionUser, Ticket, Transaction, TransactionFilters } from './types';

const NAV_ITEMS: { id: NavTab; label: string; path: string }[] = [
  { id: 'overview', label: 'Overview', path: '/app/overview' },
  { id: 'intent', label: 'Intent Studio', path: '/app/intent' },
  { id: 'transactions', label: 'Transactions', path: '/app/transactions' },
  { id: 'tickets', label: 'Tickets', path: '/app/tickets' },
  { id: 'history', label: 'History', path: '/app/history' },
];

function tabFromPath(pathname: string): NavTab {
  if (pathname.startsWith('/app/intent')) return 'intent';
  if (pathname.startsWith('/app/transactions')) return 'transactions';
  if (pathname.startsWith('/app/tickets')) return 'tickets';
  if (pathname.startsWith('/app/history')) return 'history';
  return 'overview';
}

export function App() {
  const [pathname, setPathname] = useState<string>(() => window.location.pathname || '/');
  const [returnTo, setReturnTo] = useState<string>('/app/overview');
  const [session, setSession] = useState<SessionUser | null>(null);
  const [authChecking, setAuthChecking] = useState<boolean>(() => Boolean(loadStoredSession()));
  const [productionMode, setProductionMode] = useState(false);

  // Shared typed application state
  const [transactions, setTransactions] = useState<Transaction[] | null>(null);
  const [tickets, setTickets] = useState<Ticket[] | null>(null);
  const [runs, setRuns] = useState<RunRecord[] | null>(null);
  const [selectedTransaction, setSelectedTransaction] = useState<Transaction | null>(null);
  const [detailOpen, setDetailOpen] = useState(false);
  const [transactionFilters, setTransactionFilters] = useState<TransactionFilters>({
    status: 'all',
    search: '',
  });
  const [selectedProductIds] = useState<string[]>([]);
  const [studioHandoff, setStudioHandoff] = useState<{ run: RunRecord | null; events: RunEvent[] }>({
    run: null,
    events: [],
  });
  const [tabLoading, setTabLoading] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);

  const navigate = useCallback((to: string) => {
    if (window.location.pathname !== to) {
      window.history.pushState({}, '', to);
    }
    setPathname(to);
  }, []);

  useEffect(() => {
    const onPopState = () => setPathname(window.location.pathname || '/');
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  const restoreSession = useCallback(async () => {
    const tok = await getValidAccessToken();
    if (!tok) {
      setSession(null);
      setAuthChecking(false);
      return;
    }
    setAuthChecking(true);
    setAuthError(null);
    try {
      const [me, health] = await Promise.all([api.getMe(), api.getHealth()]);
      setSession(me);
      setProductionMode(health.production_mode);
    } catch (err) {
      clearStoredSession();
      setSession(null);
      setAuthError(err instanceof Error ? err.message : 'Session expired. Please sign in again.');
    } finally {
      setAuthChecking(false);
    }
  }, []);

  useEffect(() => {
    void restoreSession();
  }, [restoreSession]);

  useEffect(() => {
    if (!authChecking && !session && pathname.startsWith('/app')) {
      setReturnTo(pathname);
      navigate('/login');
    }
  }, [authChecking, session, pathname, navigate]);

  const activeTab = tabFromPath(pathname);

  const ensureTabData = useCallback(
    async (tab: NavTab) => {
      if (!session) return;
      const needsTx = (tab === 'overview' || tab === 'transactions') && transactions === null;
      const needsTickets = (tab === 'overview' || tab === 'tickets') && tickets === null;
      const needsRuns = (tab === 'overview' || tab === 'history') && runs === null;
      if (!needsTx && !needsTickets && !needsRuns) return;

      setTabLoading(true);
      try {
        await Promise.all([
          needsTx ? api.listTransactions(undefined, { limit: 50 }).then((r) => setTransactions(r.items)) : Promise.resolve(),
          needsTickets ? api.listTickets(undefined, 50).then((r) => setTickets(r.items)) : Promise.resolve(),
          needsRuns ? api.listRuns(undefined, 20).then((r) => setRuns(r.items)) : Promise.resolve(),
        ]);
      } finally {
        setTabLoading(false);
      }
    },
    [session, transactions, tickets, runs],
  );

  useEffect(() => {
    if (session && pathname.startsWith('/app')) {
      void ensureTabData(activeTab);
    }
  }, [session, pathname, activeTab, ensureTabData]);

  // Refresh history only when a run finishes if history was previously loaded
  const refreshAfterWrite = useCallback(async () => {
    const tasks: Promise<void>[] = [];
    if (transactions !== null) {
      tasks.push(api.listTransactions(undefined, { limit: 50 }).then((r) => setTransactions(r.items)));
    }
    if (tickets !== null) {
      tasks.push(api.listTickets(undefined, 50).then((r) => setTickets(r.items)));
    }
    if (runs !== null) {
      tasks.push(api.listRuns(undefined, 20).then((r) => setRuns(r.items)));
    }
    await Promise.all(tasks);
  }, [transactions, tickets, runs]);

  function handleSelectTransaction(tx: Transaction | null, openDetail: boolean) {
    setSelectedTransaction(tx);
    setDetailOpen(openDetail);
  }

  function handleAuthenticated() {
    void restoreSession().then(() => {
      navigate(returnTo.startsWith('/app') ? returnTo : '/app/overview');
    });
  }

  function handleLogout() {
    clearStoredSession();
    setSession(null);
    setTransactions(null);
    setTickets(null);
    setRuns(null);
    setSelectedTransaction(null);
    setDetailOpen(false);
    setStudioHandoff({ run: null, events: [] });
    navigate('/');
  }

  function handleInvestigateWithIntent(tx: Transaction) {
    setSelectedTransaction(tx);
    setDetailOpen(true);
    navigate('/app/intent');
  }

  if (pathname === '/') {
    return <LandingPage isSignedIn={Boolean(session)} onNavigate={navigate} />;
  }

  if (pathname === '/login') {
    if (session) {
      navigate('/app/overview');
      return null;
    }
    return (
      <>
        {authError && (
          <div className="top-alert" role="alert">
            {authError}
          </div>
        )}
        <AuthGate onAuthenticated={handleAuthenticated} onNavigateHome={() => navigate('/')} />
      </>
    );
  }

  if (authChecking || !session) {
    return (
      <div className="auth-shell">
        <p className="muted-copy">Restoring workspace session…</p>
      </div>
    );
  }

  const txList = transactions ?? [];
  const tkList = tickets ?? [];
  const runList = runs ?? [];
  const failedTxs = txList.filter((t) => t.status === 'failed');
  const unresolvedFailed = failedTxs.filter((t) => !t.ticket_id);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-left">
          <a
            href="/"
            className="brand"
            onClick={(e) => {
              e.preventDefault();
              navigate('/');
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
                onClick={() => navigate(item.path)}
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
          <button type="button" className="btn-secondary" onClick={handleLogout}>
            Sign out
          </button>
        </div>
      </header>

      <main className="main-wrap">
        <GlobalIntentBar
          currentService={activeTab}
          currentRoute={pathname}
          selectedTransaction={selectedTransaction}
          detailOpen={detailOpen}
          transactionsLoaded={transactions !== null}
          selectedProductIds={selectedProductIds}
          onNavigate={navigate}
          onSelectTransaction={handleSelectTransaction}
          onWorkflowStarted={() => {
            if (runs !== null) {
              void api.listRuns(undefined, 20).then((r) => setRuns(r.items));
            }
          }}
          onHandoffToStudio={(run, events) => setStudioHandoff({ run, events })}
        />

        {tabLoading && <p className="muted-sub">Loading workspace records…</p>}

        {activeTab === 'overview' && (
          <div className="overview-stack">
            <section className="panel compact-panel">
              <div className="panel-head">
                <div>
                  <p className="eyebrow">WORKSPACE OVERVIEW</p>
                  <h2>{session.workspace_name}</h2>
                </div>
                <div className="action-bar" style={{ marginTop: 0 }}>
                  <button type="button" className="btn-primary" onClick={() => navigate('/app/intent')}>
                    Open Intent Studio ↗
                  </button>
                  <button type="button" className="btn-secondary" onClick={() => navigate('/app/transactions')}>
                    Transactions ({failedTxs.length} failed)
                  </button>
                </div>
              </div>
              <p className="muted-copy">
                Use the intent bar above from any page to navigate directly to a payment, or manage
                transactions and tickets manually below.
              </p>
            </section>

            <section className="metrics-grid" aria-label="Workspace metrics">
              <div className="metric-card">
                <span className="eyebrow">TRANSACTIONS</span>
                <strong className="metric-val">{txList.length}</strong>
                <span className="muted-sub">Synthetic workspace ledger</span>
              </div>
              <div className="metric-card">
                <span className="eyebrow">FAILED PAYMENTS</span>
                <strong className="metric-val danger-text">{failedTxs.length}</strong>
                <span className="muted-sub">{unresolvedFailed.length} without support ticket</span>
              </div>
              <div className="metric-card">
                <span className="eyebrow">SUPPORT TICKETS</span>
                <strong className="metric-val">{tkList.length}</strong>
                <span className="muted-sub">Unique per failed payment</span>
              </div>
              <div className="metric-card">
                <span className="eyebrow">WORKFLOW RUNS</span>
                <strong className="metric-val">{runList.length}</strong>
                <span className="muted-sub">Verified audit history</span>
              </div>
            </section>
          </div>
        )}

        {activeTab === 'intent' && (
          <IntentCanvas
            role={session.role}
            productionMode={productionMode}
            contextTx={selectedTransaction}
            detailOpen={detailOpen}
            currentRoute={pathname}
            initialRun={studioHandoff.run}
            initialEvents={studioHandoff.events}
            onNavigate={navigate}
            onSelectTransaction={handleSelectTransaction}
            onClearContextTx={() => handleSelectTransaction(null, false)}
            onWriteCompleted={refreshAfterWrite}
          />
        )}

        {activeTab === 'transactions' && (
          <TransactionsView
            role={session.role}
            transactions={txList}
            selectedTransaction={selectedTransaction}
            detailOpen={detailOpen}
            filters={transactionFilters}
            onFiltersChange={setTransactionFilters}
            onSelectTransaction={handleSelectTransaction}
            onTicketCreated={refreshAfterWrite}
            onInvestigateWithIntent={handleInvestigateWithIntent}
          />
        )}

        {activeTab === 'tickets' && <TicketsView tickets={tkList} />}

        {activeTab === 'history' && (
          <HistoryView runs={runList} actorDisplayName={session.name || session.email} />
        )}
      </main>
    </div>
  );
}
