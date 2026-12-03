import { useCallback, useEffect, useMemo, useState } from 'react';

import { api } from './api';
import { clearStoredSession, getValidAccessToken, loadStoredSession } from './authSession';
import { AuthGate } from './components/AuthGate';
import { BrandMark } from './components/BrandMark';
import { GlobalIntentBar } from './components/GlobalIntentBar';
import { HistoryView } from './components/HistoryView';
import { IntentCanvas } from './components/IntentCanvas';
import { LandingPage } from './components/LandingPage';
import { ProductsView } from './components/ProductsView';
import { ReportsView } from './components/ReportsView';
import { TicketsView } from './components/TicketsView';
import { TransactionsView } from './components/TransactionsView';
import type {
  MonthlyReport,
  NavTab,
  Product,
  ProductFilters,
  RunEvent,
  RunRecord,
  SessionUser,
  Ticket,
  Transaction,
  TransactionFilters,
} from './types';
import type { UiDispatchHandlers } from './uiDispatcher';

const NAV_ITEMS: { id: NavTab; label: string; path: string }[] = [
  { id: 'overview', label: 'Overview', path: '/app/overview' },
  { id: 'intent', label: 'Intent Studio', path: '/app/intent' },
  { id: 'products', label: 'Products', path: '/app/products' },
  { id: 'transactions', label: 'Payments', path: '/app/transactions' },
  { id: 'tickets', label: 'Support', path: '/app/tickets' },
  { id: 'reports', label: 'Reports', path: '/app/reports' },
  { id: 'history', label: 'History', path: '/app/history' },
];

function tabFromPath(pathname: string): NavTab {
  if (pathname.startsWith('/app/intent')) return 'intent';
  if (pathname.startsWith('/app/products')) return 'products';
  if (pathname.startsWith('/app/transactions')) return 'transactions';
  if (pathname.startsWith('/app/tickets')) return 'tickets';
  if (pathname.startsWith('/app/reports')) return 'reports';
  if (pathname.startsWith('/app/history')) return 'history';
  return 'overview';
}

export function App() {
  const [pathname, setPathname] = useState<string>(() => window.location.pathname || '/');
  const [returnTo, setReturnTo] = useState<string>('/app/overview');
  const [session, setSession] = useState<SessionUser | null>(null);
  const [authChecking, setAuthChecking] = useState<boolean>(() => Boolean(loadStoredSession()));
  const [productionMode, setProductionMode] = useState(false);

  // Shared typed application state across all 4 services
  const [transactions, setTransactions] = useState<Transaction[] | null>(null);
  const [products, setProducts] = useState<Product[] | null>(null);
  const [tickets, setTickets] = useState<Ticket[] | null>(null);
  const [runs, setRuns] = useState<RunRecord[] | null>(null);

  const [selectedTransaction, setSelectedTransaction] = useState<Transaction | null>(null);
  const [detailOpen, setDetailOpen] = useState(false);
  const [transactionFilters, setTransactionFilters] = useState<TransactionFilters>({ status: 'all', search: '' });
  const [txPage, setTxPage] = useState(0);

  const [selectedProductIds, setSelectedProductIds] = useState<string[]>([]);
  const [comparisonOpen, setComparisonOpen] = useState(false);
  const [productFilters, setProductFilters] = useState<ProductFilters>({
    category: 'all',
    maxPriceInr: '',
    sortBy: 'price_asc',
    search: '',
  });

  const [report, setReport] = useState<MonthlyReport | null>(null);
  const [reportDateFrom, setReportDateFrom] = useState('');
  const [reportDateTo, setReportDateTo] = useState('');

  const [ticketFilterStatus, setTicketFilterStatus] = useState<'all' | 'open' | 'resolved'>('all');
  const [highlightedTicketIds, setHighlightedTicketIds] = useState<string[]>([]);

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
      const needsProd = tab === 'products' && products === null;
      const needsTickets = (tab === 'overview' || tab === 'tickets') && tickets === null;
      const needsRuns = (tab === 'overview' || tab === 'history') && runs === null;
      if (!needsTx && !needsProd && !needsTickets && !needsRuns) return;

      setTabLoading(true);
      try {
        await Promise.all([
          needsTx ? api.listTransactions(undefined, { limit: 50 }).then((r) => setTransactions(r.items)) : Promise.resolve(),
          needsProd ? api.listProducts(undefined, { limit: 50 }).then((r) => setProducts(r.items)) : Promise.resolve(),
          needsTickets ? api.listTickets(undefined, { limit: 50 }).then((r) => setTickets(r.items)) : Promise.resolve(),
          needsRuns ? api.listRuns(undefined, 20).then((r) => setRuns(r.items)) : Promise.resolve(),
        ]);
      } finally {
        setTabLoading(false);
      }
    },
    [session, transactions, products, tickets, runs],
  );

  useEffect(() => {
    if (session && pathname.startsWith('/app')) {
      void ensureTabData(activeTab);
    }
  }, [session, pathname, activeTab, ensureTabData]);

  const refreshAfterWrite = useCallback(async () => {
    const tasks: Promise<void>[] = [];
    if (transactions !== null) {
      tasks.push(api.listTransactions(undefined, { limit: 50 }).then((r) => setTransactions(r.items)));
    }
    if (tickets !== null) {
      tasks.push(api.listTickets(undefined, { limit: 50 }).then((r) => setTickets(r.items)));
    }
    if (runs !== null) {
      tasks.push(api.listRuns(undefined, 20).then((r) => setRuns(r.items)));
    }
    await Promise.all(tasks);
  }, [transactions, tickets, runs]);

  const handleSelectTransaction = useCallback((tx: Transaction | null, openDetail: boolean) => {
    if (tx) {
      setTransactions((prev) => {
        if (!prev) return [tx];
        const idx = prev.findIndex((item) => item.id === tx.id);
        if (idx >= 0) {
          const copy = [...prev];
          copy[idx] = tx;
          return copy;
        }
        return [tx, ...prev];
      });
    }
    setSelectedTransaction(tx);
    setDetailOpen(openDetail);
  }, []);

  const fetchTransactionsPage = useCallback(
    async (page: number, nextFilters: TransactionFilters) => {
      if (!session) return;
      const res = await api.listTransactions(undefined, {
        limit: 50,
        offset: page * 50,
        status: nextFilters.status !== 'all' ? nextFilters.status : undefined,
        search: nextFilters.search.trim() || undefined,
      });
      setTransactions(res.items);
    },
    [session],
  );

  const handleTransactionFiltersChange = useCallback(
    (next: TransactionFilters) => {
      setTransactionFilters(next);
      setTxPage(0);
      void fetchTransactionsPage(0, next);
    },
    [fetchTransactionsPage],
  );

  const handleTxPageChange = useCallback(
    (nextPage: number) => {
      const clamped = Math.max(0, nextPage);
      setTxPage(clamped);
      void fetchTransactionsPage(clamped, transactionFilters);
    },
    [fetchTransactionsPage, transactionFilters],
  );

  const dispatchHandlers: UiDispatchHandlers = useMemo(
    () => ({
      navigate,
      setSelectedTransaction: handleSelectTransaction,
      setTransactionFilters,
      setProductFilters: (next) => setProductFilters((prev) => ({ ...prev, ...next })),
      setSelectedProductIds: (ids, openComp) => {
        setSelectedProductIds(ids);
        setComparisonOpen(openComp);
      },
      setReportState: (rep, from, to) => {
        if (rep) setReport(rep);
        if (from) setReportDateFrom(from);
        if (to) setReportDateTo(to);
      },
      setTicketFilterStatus: (status, highlightIds) => {
        setTicketFilterStatus(status);
        setHighlightedTicketIds(highlightIds);
      },
    }),
    [navigate, handleSelectTransaction],
  );

  function handleAuthenticated() {
    void restoreSession().then(() => {
      navigate(returnTo.startsWith('/app') ? returnTo : '/app/overview');
    });
  }

  function handleLogout() {
    clearStoredSession();
    setSession(null);
    setTransactions(null);
    setProducts(null);
    setTickets(null);
    setRuns(null);
    setSelectedTransaction(null);
    setDetailOpen(false);
    setSelectedProductIds([]);
    setComparisonOpen(false);
    setReport(null);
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
  const prodList = products ?? [];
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
          reportDateFrom={reportDateFrom}
          reportDateTo={reportDateTo}
          dispatchHandlers={dispatchHandlers}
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
                    Intent Studio ↗
                  </button>
                  <button type="button" className="btn-secondary" onClick={() => navigate('/app/products')}>
                    Products
                  </button>
                  <button type="button" className="btn-secondary" onClick={() => navigate('/app/transactions')}>
                    Payments ({failedTxs.length} failed)
                  </button>
                </div>
              </div>
              <p className="muted-copy">
                Use the global intent bar above from any page to navigate across Products, Payments,
                Support, and Reports — or browse each service manually.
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
            dispatchHandlers={dispatchHandlers}
            onClearContextTx={() => handleSelectTransaction(null, false)}
            onWriteCompleted={refreshAfterWrite}
          />
        )}

        {activeTab === 'products' && (
          <ProductsView
            products={prodList}
            filters={productFilters}
            selectedProductIds={selectedProductIds}
            comparisonOpen={comparisonOpen}
            onFiltersChange={setProductFilters}
            onSelectedProductIdsChange={(ids, openComp) => {
              setSelectedProductIds(ids);
              setComparisonOpen(openComp);
            }}
          />
        )}

        {activeTab === 'transactions' && (
          <TransactionsView
            role={session.role}
            transactions={txList}
            selectedTransaction={selectedTransaction}
            detailOpen={detailOpen}
            filters={transactionFilters}
            page={txPage}
            onPageChange={handleTxPageChange}
            onFiltersChange={handleTransactionFiltersChange}
            onSelectTransaction={handleSelectTransaction}
            onTicketCreated={refreshAfterWrite}
            onInvestigateWithIntent={handleInvestigateWithIntent}
          />
        )}

        {activeTab === 'tickets' && (
          <TicketsView
            role={session.role}
            tickets={tkList}
            statusFilter={ticketFilterStatus}
            highlightedTicketIds={highlightedTicketIds}
            onFilterChange={setTicketFilterStatus}
            onTicketUpdated={refreshAfterWrite}
          />
        )}

        {activeTab === 'reports' && (
          <ReportsView
            report={report}
            dateFrom={reportDateFrom}
            dateTo={reportDateTo}
            onReportUpdated={(rep, from, to) => {
              setReport(rep);
              setReportDateFrom(from);
              setReportDateTo(to);
            }}
          />
        )}

        {activeTab === 'history' && (
          <HistoryView runs={runList} actorDisplayName={session.name || session.email} />
        )}
      </main>
    </div>
  );
}
