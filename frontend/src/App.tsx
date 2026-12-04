import {
  Activity,
  ChevronLeft,
  Command,
  FileBarChart,
  Home,
  Keyboard,
  LayoutGrid,
  LifeBuoy,
  LogOut,
  Menu,
  Package,
  Send,
  Wallet,
  X,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { api } from './api';
import { clearStoredSession, getValidAccessToken, loadStoredSession } from './authSession';
import { AuthGate } from './components/AuthGate';
import { HistoryView } from './components/HistoryView';
import { Inspector } from './components/Inspector';
import { LandingPage } from './components/LandingPage';
import { ProductsView } from './components/ProductsView';
import { ReportsView } from './components/ReportsView';
import { TicketsView } from './components/TicketsView';
import { TransactionsView } from './components/TransactionsView';
import { objectiveTitle, runLabel, runTone } from './lib/status';
import type {
  IntentContext,
  MonthlyReport,
  NavTab,
  OverviewMetrics,
  Product,
  ProductFilters,
  RunEvent,
  RunRecord,
  SessionUser,
  StructuredIntent,
  Ticket,
  Transaction,
  TransactionFilters,
  UiActionCommand,
} from './types';
import { Logo } from './ui/Logo';
import { dispatchUiActions, type UiDispatchHandlers } from './uiDispatcher';

const NAV_ITEMS: { id: NavTab; label: string; path: string; icon: typeof Home }[] = [
  { id: 'overview', label: 'Overview', path: '/app/overview', icon: Home },
  { id: 'products', label: 'Products', path: '/app/products', icon: Package },
  { id: 'transactions', label: 'Payments', path: '/app/transactions', icon: Wallet },
  { id: 'tickets', label: 'Support', path: '/app/tickets', icon: LifeBuoy },
  { id: 'reports', label: 'Reports', path: '/app/reports', icon: FileBarChart },
  { id: 'history', label: 'Activity', path: '/app/history', icon: Activity },
];

const SUGGESTIONS = [
  'Find why PAY-SYN-1001 failed.',
  'Compare three laptops under ₹80,000.',
  "Prepare a report using last month's data.",
  'Create support tickets for failed payments without one in the last 7 days.',
];

function tabFromPath(pathname: string): NavTab {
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
  const [authError, setAuthError] = useState<string | null>(null);

  // Shared typed application state across all services
  const [overview, setOverview] = useState<OverviewMetrics | null>(null);
  const [transactions, setTransactions] = useState<Transaction[] | null>(null);
  const [txTotalCount, setTxTotalCount] = useState<number | null>(null);
  const [txLoading, setTxLoading] = useState(false);
  const [txError, setTxError] = useState<string | null>(null);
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
  const [ticketSearch, setTicketSearch] = useState('');
  const [ticketPage, setTicketPage] = useState(0);
  const [tkLoading, setTkLoading] = useState(false);
  const [highlightedTicketIds, setHighlightedTicketIds] = useState<string[]>([]);
  const [selectedTicketId, setSelectedTicketId] = useState<string | null>(null);
  const [lastCreatedTicketIds, setLastCreatedTicketIds] = useState<string[]>([]);
  const [activeIntentFilters, setActiveIntentFilters] = useState<Record<string, unknown>>({});
  const [consoleSuggestionsOpen, setConsoleSuggestionsOpen] = useState(false);

  // Workspace shell UI state
  const [collapsed, setCollapsed] = useState(false);
  const [mobileNav, setMobileNav] = useState(false);
  const [palette, setPalette] = useState(false);
  const [shortcuts, setShortcuts] = useState(false);
  const [accountMenu, setAccountMenu] = useState(false);

  // Live intent console + workflow inspector state
  const [intentQuery, setIntentQuery] = useState('');
  const [intentBusy, setIntentBusy] = useState(false);
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [activeRun, setActiveRun] = useState<RunRecord | null>(null);
  const [activeEvents, setActiveEvents] = useState<RunEvent[]>([]);
  const [activeInterpreted, setActiveInterpreted] = useState<StructuredIntent | null>(null);
  const [runOriginContext, setRunOriginContext] = useState<IntentContext | null>(null);
  const [clarification, setClarification] = useState<{ question: string; type?: string | null } | null>(null);
  const [bannerNotice, setBannerNotice] = useState<{ kind: 'info' | 'gate' | 'danger'; message: string } | null>(null);
  const intentInputRef = useRef<HTMLInputElement>(null);

  const activeTab = useMemo(() => tabFromPath(pathname), [pathname]);

  const navigate = useCallback((nextPath: string) => {
    if (window.location.pathname !== nextPath) {
      window.history.pushState({}, '', nextPath);
    }
    setPathname(nextPath);
    setMobileNav(false);
    setInspectorOpen(false);
    setBannerNotice((prev) => (prev?.kind === 'info' ? null : prev));
  }, []);

  useEffect(() => {
    const onPop = () => setPathname(window.location.pathname || '/');
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  // Global keyboard shortcuts (Cmd/Ctrl+K, /, Esc)
  useEffect(() => {
    if (!session) return;
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPalette(true);
      }
      if (
        e.key === '/' &&
        !(e.target instanceof HTMLInputElement) &&
        !(e.target instanceof HTMLTextAreaElement)
      ) {
        e.preventDefault();
        intentInputRef.current?.focus();
      }
      if (e.key === 'Escape') {
        setPalette(false);
        setShortcuts(false);
        setAccountMenu(false);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [session]);

  const restoreSession = useCallback(async () => {
    setAuthChecking(true);
    setAuthError(null);
    const token = await getValidAccessToken();
    if (!token) {
      setSession(null);
      setAuthChecking(false);
      return;
    }
    try {
      const me = await api.getMe();
      setSession(me);
    } catch (err) {
      clearStoredSession();
      setSession(null);
      setAuthError(err instanceof Error ? err.message : 'Session validation failed.');
    } finally {
      setAuthChecking(false);
    }
  }, []);

  useEffect(() => {
    void restoreSession();
  }, [restoreSession]);

  // Route guard for /app/*
  useEffect(() => {
    if (authChecking) return;
    if (pathname.startsWith('/app') && !session) {
      setReturnTo(pathname);
      navigate('/login');
    }
  }, [authChecking, navigate, pathname, session]);

  // Lazy route-scoped data loading
  useEffect(() => {
    if (!session || !pathname.startsWith('/app')) return;
    const tab = tabFromPath(pathname);
    const tasks: Promise<unknown>[] = [];

    if (tab === 'overview' && overview === null) {
      tasks.push(api.getOverview(180).then((r) => setOverview(r)));
    }
    if (tab === 'transactions' && transactions === null) {
      setTxLoading(true);
      tasks.push(
        api
          .listTransactions(undefined, { limit: 50 })
          .then((r) => {
            setTransactions(r.items);
            setTxTotalCount(r.total_count ?? r.items.length);
          })
          .finally(() => setTxLoading(false)),
      );
    }
    if (tab === 'products' && products === null) {
      tasks.push(api.listProducts(undefined, { limit: 50 }).then((r) => setProducts(r.items)));
    }
    if (tab === 'tickets' && tickets === null) {
      setTkLoading(true);
      tasks.push(
        api
          .listTickets(undefined, { limit: 50, offset: ticketPage * 50 })
          .then((r) => setTickets(r.items))
          .finally(() => setTkLoading(false)),
      );
    }
    if ((tab === 'overview' || tab === 'history') && runs === null) {
      tasks.push(api.listRuns(undefined, 20).then((r) => setRuns(r.items)));
    }

    if (tasks.length > 0) {
      void Promise.all(tasks).catch((err: unknown) => {
        if (err instanceof Error && err.message.toLowerCase().includes('unauthorized')) {
          clearStoredSession();
          setSession(null);
          navigate('/login');
        }
      });
    }
  }, [session, pathname, overview, transactions, products, tickets, runs, navigate]);

  const refreshAfterWrite = useCallback(async () => {
    const tasks: Promise<unknown>[] = [];
    if (overview !== null) {
      tasks.push(api.getOverview(180).then((r) => setOverview(r)));
    }
    if (transactions !== null) {
      tasks.push(
        api.listTransactions(undefined, { limit: 50, offset: txPage * 50 }).then((r) => {
          setTransactions(r.items);
          setTxTotalCount(r.total_count ?? r.items.length);
        }),
      );
    }
    if (tickets !== null) {
      tasks.push(
        api
          .listTickets(undefined, {
            limit: 50,
            offset: ticketPage * 50,
            status: ticketFilterStatus !== 'all' ? ticketFilterStatus : undefined,
            search: ticketSearch.trim() || undefined,
          })
          .then((r) => setTickets(r.items)),
      );
    }
    if (runs !== null) {
      tasks.push(api.listRuns(undefined, 20).then((r) => setRuns(r.items)));
    }
    await Promise.all(tasks);
  }, [overview, transactions, tickets, runs, txPage, ticketPage, ticketFilterStatus, ticketSearch]);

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
      setTxLoading(true);
      setTxError(null);
      try {
        const res = await api.listTransactions(undefined, {
          limit: 50,
          offset: page * 50,
          status: nextFilters.status !== 'all' ? nextFilters.status : undefined,
          search: nextFilters.search.trim() || undefined,
        });
        setTransactions(res.items);
        setTxTotalCount(res.total_count ?? res.items.length);
      } catch (err: unknown) {
        setTxError(err instanceof Error ? err.message : 'Unable to load transactions.');
      } finally {
        setTxLoading(false);
      }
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

  const fetchTicketsPage = useCallback(
    async (page: number, nextStatus: 'all' | 'open' | 'resolved', nextSearch: string) => {
      if (!session) return;
      setTkLoading(true);
      try {
        const res = await api.listTickets(undefined, {
          limit: 50,
          offset: page * 50,
          status: nextStatus !== 'all' ? nextStatus : undefined,
          search: nextSearch.trim() || undefined,
        });
        setTickets(res.items);
      } finally {
        setTkLoading(false);
      }
    },
    [session],
  );

  const handleTicketFilterChange = useCallback(
    (nextStatus: 'all' | 'open' | 'resolved') => {
      setTicketFilterStatus(nextStatus);
      setTicketPage(0);
      void fetchTicketsPage(0, nextStatus, ticketSearch);
    },
    [fetchTicketsPage, ticketSearch],
  );

  const handleTicketSearchChange = useCallback(
    (nextSearch: string) => {
      setTicketSearch(nextSearch);
      setTicketPage(0);
      void fetchTicketsPage(0, ticketFilterStatus, nextSearch);
    },
    [fetchTicketsPage, ticketFilterStatus],
  );

  const handleTicketPageChange = useCallback(
    (nextPage: number) => {
      const clamped = Math.max(0, nextPage);
      setTicketPage(clamped);
      void fetchTicketsPage(clamped, ticketFilterStatus, ticketSearch);
    },
    [fetchTicketsPage, ticketFilterStatus, ticketSearch],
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
      setTicketFilterStatus: (status, highlightIds, selTicketId, search) => {
        setTicketFilterStatus(status);
        setHighlightedTicketIds(highlightIds);
        if (search !== undefined) setTicketSearch(search);
        if (selTicketId !== undefined) setSelectedTicketId(selTicketId);
      },
    }),
    [navigate, handleSelectTransaction],
  );

  const applyCompletedRun = useCallback(
    async (run: RunRecord, events: RunEvent[], interpreted: StructuredIntent | null) => {
      setActiveRun(run);
      setActiveEvents(events);
      const uiActions = (run.result?.ui_actions || []) as UiActionCommand[];
      const rawTx = (run.result?.transaction || null) as Transaction | null;
      const relatedTicket = run.result?.related_ticket as Record<string, unknown> | null | undefined;
      const mergedTx: Transaction | null = rawTx
        ? {
            ...rawTx,
            ticket_id: (relatedTicket?.id as string | undefined) ?? rawTx.ticket_id ?? null,
            ticket_status: (relatedTicket?.status as string | undefined) ?? rawTx.ticket_status ?? null,
            ticket_summary: (relatedTicket?.summary as string | undefined) ?? rawTx.ticket_summary ?? null,
          }
        : null;

      const comparison = run.result?.comparison as { products?: Product[] } | undefined;
      const rep = (run.result?.report || null) as MonthlyReport | null;
      const filteredTxs = (run.result?.transactions || null) as Transaction[] | null;
      const filteredTickets = (run.result?.tickets || null) as Ticket[] | null;
      const createdTickets = (run.result?.created_tickets || []) as Ticket[];
      const linkedTicket = (run.result?.related_ticket || null) as Ticket | null;
      if (createdTickets.length > 0) {
        setLastCreatedTicketIds(createdTickets.map((t) => t.id));
        setTickets((prev) => {
          const existingIds = new Set((prev || []).map((t) => t.id));
          const fresh = createdTickets.filter((t) => !existingIds.has(t.id));
          return [...fresh, ...(prev || [])];
        });
      }

      if (interpreted?.objective === 'filter_payments') {
        if (Array.isArray(filteredTxs)) {
          setTransactions(filteredTxs);
          setTxTotalCount(filteredTxs.length);
          setTxPage(0);
        }
        setActiveIntentFilters({
          ...(interpreted.filters || {}),
          ...(interpreted.time_range_days ? { time_range_days: interpreted.time_range_days } : {}),
        });
      } else if (interpreted?.objective === 'list_tickets' && Array.isArray(filteredTickets)) {
        setTickets(filteredTickets);
        setTicketPage(0);
      } else if (interpreted?.objective === 'open_linked_ticket' && Array.isArray(filteredTickets)) {
        setTickets(filteredTickets);
        setTicketPage(0);
        if (linkedTicket) setSelectedTicketId(linkedTicket.id);
      } else if (interpreted?.objective === 'triage_failed_payments' && createdTickets.length > 0) {
        setActiveIntentFilters({});
      }

      if (uiActions.length > 0) {
        const outcome = dispatchUiActions(
          uiActions,
          { fetchedTx: mergedTx, comparedProducts: comparison?.products, report: rep },
          pathname,
          selectedTransaction?.id ?? null,
          detailOpen,
          dispatchHandlers,
        );
        setBannerNotice({
          kind: 'info',
          message: `Completed in ${run.plan.steps.length} step${run.plan.steps.length === 1 ? '' : 's'}.`,
        });
        const exportAction = uiActions.find((a) => a.type === 'OPEN_REPORT' && Boolean(a.params?.export_csv));
        if (exportAction && rep) {
          void api.downloadMonthlyCsv({ from: rep.date_from, to: rep.date_to });
        }
        if (outcome.confirmedActions.length > 0) {
          const ackRes = await api.acknowledgeUiActions(run.id, {
            confirmed_actions: outcome.confirmedActions,
            route: outcome.finalRoute,
            selected_transaction_id: outcome.selectedTransactionId,
            detail_open: outcome.detailOpen,
          });
          setActiveRun(ackRes.run);
          setActiveEvents(ackRes.events);
        }
      } else if (run.plan.status === 'no_op_satisfied') {
        if (mergedTx) {
          dispatchHandlers.setSelectedTransaction(mergedTx, true);
        }
        setBannerNotice({
          kind: 'info',
          message: String(run.result?.message || run.plan.reason || 'Objective already satisfied.'),
        });
      } else if (interpreted?.objective === 'investigate_payment' && mergedTx) {
        dispatchHandlers.setSelectedTransaction(mergedTx, true);
        setBannerNotice({
          kind: 'info',
          message: `${mergedTx.reference} (${mergedTx.failure_code || mergedTx.status}) verified in Payments (0 extra steps needed).`,
        });
      }

      if (createdTickets.length > 0 || interpreted?.objective === 'resolve_ticket') {
        await refreshAfterWrite();
      } else if (runs !== null) {
        void api.listRuns(undefined, 20).then((r) => setRuns(r.items));
      }
    },
    [detailOpen, dispatchHandlers, pathname, refreshAfterWrite, selectedTransaction?.id],
  );

  const launchIntent = useCallback(
    async (rawText: string) => {
      const trimmed = rawText.trim();
      if (!trimmed || intentBusy) return;
      setIntentQuery(trimmed);
      setIntentBusy(true);
      setBannerNotice(null);
      setClarification(null);

      const ctx: IntentContext = {
        current_view: detailOpen && selectedTransaction ? 'transaction_detail' : activeTab,
        transaction_id: selectedTransaction?.id ?? null,
        transaction_reference: selectedTransaction?.reference ?? null,
        loaded_transactions: transactions !== null,
        context_loaded_at: new Date().toISOString(),
        product_ids: selectedProductIds,
        report_date_from: reportDateFrom || undefined,
        report_date_to: reportDateTo || undefined,
        active_filters: activeIntentFilters,
        last_created_ticket_ids: lastCreatedTicketIds,
        selected_ticket_id: selectedTicketId,
      };
      setRunOriginContext(ctx);
      setInspectorOpen(false);

      try {
        const interpreted = await api.interpretIntent(undefined, trimmed, ctx);
        setActiveInterpreted(interpreted);

        if (interpreted.clarification_needed) {
          if (interpreted.clarification_type === 'select_products') {
            const f = interpreted.filters || {};
            dispatchHandlers.setProductFilters({
              category: typeof f.category === 'string' ? f.category : 'all',
              maxPriceInr: typeof f.max_price_minor === 'number' ? String(Math.round(f.max_price_minor / 100)) : '',
              sortBy: (f.sort_by as ProductFilters['sortBy']) || 'price_asc',
            });
            if (Array.isArray(interpreted.product_ids)) {
              dispatchHandlers.setSelectedProductIds(interpreted.product_ids, false);
            }
            navigate('/app/products');
          }
          const msg = interpreted.clarification_question || 'Please provide additional details.';
          setClarification({ question: msg, type: interpreted.clarification_type });
          setBannerNotice({ kind: 'gate', message: msg });
          setInspectorOpen(true);
          return;
        }

        if (interpreted.objective === 'unsupported') {
          const msg = interpreted.unsupported_reason || 'This request is outside the supported workspace actions.';
          setBannerNotice({ kind: 'danger', message: msg });
          setInspectorOpen(true);
          return;
        }

        const planned = await api.planRun(undefined, interpreted, ctx, true, false);
        const { run, events } = planned;
        setActiveRun(run);
        setActiveEvents(events);

        if (run.status === 'blocked') {
          setBannerNotice({
            kind: 'danger',
            message: run.plan.reason || 'You do not have permission for this workflow.',
          });
          setInspectorOpen(true);
          return;
        }

        if (run.plan.requires_approval && run.status === 'planned') {
          setBannerNotice({
            kind: 'gate',
            message: `Approval required for ${run.plan.proposed_targets?.length || 0} record(s). Review scope in the inspector.`,
          });
          setInspectorOpen(true);
          return;
        }

        await applyCompletedRun(run, events, interpreted);
      } catch (err: unknown) {
        setBannerNotice({
          kind: 'danger',
          message: err instanceof Error ? err.message : 'Workflow failed.',
        });
        setInspectorOpen(true);
      } finally {
        setIntentBusy(false);
      }
    },
    [
      activeIntentFilters,
      activeTab,
      applyCompletedRun,
      detailOpen,
      intentBusy,
      lastCreatedTicketIds,
      navigate,
      reportDateFrom,
      reportDateTo,
      selectedProductIds,
      selectedTicketId,
      selectedTransaction,
      transactions,
    ],
  );

  const handleApproveRun = useCallback(async () => {
    if (!activeRun || intentBusy) return;
    setIntentBusy(true);
    try {
      const res = await api.approveAndExecuteRun(undefined, activeRun.id);
      await applyCompletedRun(res.run, res.events, activeInterpreted);
    } catch (err) {
      setBannerNotice({ kind: 'danger', message: err instanceof Error ? err.message : 'Approval execution failed.' });
    } finally {
      setIntentBusy(false);
    }
  }, [activeInterpreted, activeRun, applyCompletedRun, intentBusy]);

  const handleRetryRun = useCallback(async () => {
    if (!activeRun || intentBusy) return;
    setIntentBusy(true);
    try {
      const res = await api.executeRun(undefined, activeRun.id, false);
      await applyCompletedRun(res.run, res.events, activeInterpreted);
    } catch (err) {
      setBannerNotice({ kind: 'danger', message: err instanceof Error ? err.message : 'Retry failed.' });
    } finally {
      setIntentBusy(false);
    }
  }, [activeInterpreted, activeRun, applyCompletedRun, intentBusy]);

  const handleCancelRun = useCallback(async () => {
    if (!activeRun || intentBusy) return;
    setIntentBusy(true);
    try {
      const res = await api.cancelRun(activeRun.id);
      setActiveRun(res.run);
      setActiveEvents(res.events);
      setBannerNotice({ kind: 'info', message: 'Approval cancelled. No writes executed.' });
      if (runs !== null) {
        void api.listRuns(undefined, 20).then((r) => setRuns(r.items));
      }
    } catch {
      setActiveRun({ ...activeRun, status: 'cancelled' });
      setBannerNotice({ kind: 'info', message: 'Approval cancelled. No writes executed.' });
    } finally {
      setIntentBusy(false);
    }
  }, [activeRun, intentBusy, runs]);

  function handleAuthenticated() {
    void restoreSession().then(() => {
      navigate(returnTo.startsWith('/app') ? returnTo : '/app/overview');
    });
  }

  function handleLogout() {
    clearStoredSession();
    setSession(null);
    setOverview(null);
    setTransactions(null);
    setTxTotalCount(null);
    setProducts(null);
    setTickets(null);
    setRuns(null);
    setSelectedTransaction(null);
    setDetailOpen(false);
    setSelectedProductIds([]);
    setComparisonOpen(false);
    setReport(null);
    setActiveRun(null);
    setActiveEvents([]);
    setActiveInterpreted(null);
    setRunOriginContext(null);
    setClarification(null);
    setBannerNotice(null);
    setLastCreatedTicketIds([]);
    setActiveIntentFilters({});
    setSelectedTicketId(null);
    setTicketSearch('');
    setTicketPage(0);
    navigate('/');
  }

  function handleInvestigateWithIntent(tx: Transaction) {
    setSelectedTransaction(tx);
    setDetailOpen(true);
    intentInputRef.current?.focus();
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
          <div className="form-error" role="alert" style={{ margin: 16 }}>
            {authError}
          </div>
        )}
        <AuthGate onAuthenticated={handleAuthenticated} onNavigateHome={() => navigate('/')} />
      </>
    );
  }

  if (authChecking || !session) {
    return (
      <div className="login" style={{ placeItems: 'center', display: 'grid' }}>
        <p className="muted">Restoring workspace session…</p>
      </div>
    );
  }

  const txList = transactions ?? [];
  const prodList = products ?? [];
  const tkList = tickets ?? [];
  const runList = runs ?? [];
  const compactConsole = activeTab !== 'overview';

  return (
    <div className={`shell ${collapsed ? 'collapsed' : ''}`}>
      <div className={`scrim ${mobileNav ? 'open' : ''}`} onClick={() => setMobileNav(false)} />

      <aside className={`sidebar ${mobileNav ? 'open' : ''}`}>
        <Logo compact={collapsed} onClick={() => navigate('/app/overview')} />
        <div className="workspace-id">
          <span className="pill iris">IO</span>
          <span>
            <b>{session.workspace_name}</b>
            <small>{session.role} · synthetic workspace</small>
          </span>
        </div>

        <nav className="nav-list" aria-label="Main navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                type="button"
                className={activeTab === item.id ? 'active' : ''}
                onClick={() => navigate(item.path)}
              >
                <Icon size={16} />
                <span className="label">{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="sidebar-foot">
          <button type="button" className="quiet" onClick={() => setShortcuts(true)}>
            <Keyboard size={16} />
            <span>Keyboard shortcuts</span>
          </button>
          <button type="button" className="quiet" onClick={() => setPalette(true)}>
            <Command size={16} />
            <span>Command palette</span>
          </button>
          <button type="button" className="quiet" onClick={() => setCollapsed((c) => !c)}>
            <ChevronLeft size={16} />
            <span>{collapsed ? 'Expand' : 'Collapse'}</span>
          </button>
          <button type="button" className="quiet" onClick={handleLogout}>
            <LogOut size={16} />
            <span>Sign out</span>
          </button>
        </div>
      </aside>

      <div className="canvas">
        <header className="topbar">
          <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
            <button
              type="button"
              className="mobile-toggle quiet"
              onClick={() => setMobileNav(true)}
              aria-label="Open navigation"
            >
              <Menu size={18} />
            </button>
            <div className="crumb">
              <span>IntentOS</span>
              <b>/</b>
              <span>{NAV_ITEMS.find((n) => n.id === activeTab)?.label || activeTab}</span>
            </div>
          </div>

          <button type="button" className="btn btn-ghost" onClick={() => setPalette(true)}>
            Intent <kbd className="pill">⌘K</kbd>
          </button>

          <div className="account">
            <button type="button" onClick={() => setAccountMenu((a) => !a)} aria-expanded={accountMenu}>
              <b>{session.name}</b>
              <small>
                {session.role} · {session.email}
              </small>
            </button>
            {accountMenu && (
              <div
                className="metric account-menu"
                style={{ position: 'absolute', right: 18, top: 58, zIndex: 12, width: 260 }}
              >
                <p className="muted" style={{ marginTop: 0 }}>
                  Workspace: <b>{session.workspace_name}</b> ({session.role})
                </p>
                <button type="button" className="quiet" onClick={handleLogout}>
                  <LogOut size={14} /> Sign out
                </button>
              </div>
            )}
          </div>
        </header>

        <div className="page">
          <section className={`intent-console ${compactConsole ? 'compact' : ''}`}>
            <div className="inspector-head">
              <span className="eyebrow">Global intent</span>
              <span className="context-chip">
                {activeTab}
                {selectedTransaction ? ` · ${selectedTransaction.reference}` : ''}
                {selectedProductIds.length > 0 ? ` · ${selectedProductIds.length} products` : ''}
              </span>
            </div>

            <form
              className="global-intent-form intent-row"
              onSubmit={(e) => {
                e.preventDefault();
                void launchIntent(intentQuery);
              }}
            >
              <LayoutGrid size={16} />
              <input
                ref={intentInputRef}
                type="text"
                value={intentQuery}
                onFocus={() => setConsoleSuggestionsOpen(true)}
                onBlur={() => window.setTimeout(() => setConsoleSuggestionsOpen(false), 180)}
                onChange={(e) => setIntentQuery(e.target.value)}
                placeholder="Describe what you want to accomplish (e.g. Find why PAY-SYN-1001 failed)"
                aria-label="Global intent bar"
                aria-busy={intentBusy}
                disabled={intentBusy}
              />
              <button className="btn btn-primary" type="submit" disabled={intentBusy || !intentQuery.trim()}>
                {intentBusy ? 'Running…' : 'Run intent'} <Send size={14} />
              </button>
            </form>

            {bannerNotice && (
              <div
                className={`alert-banner ${bannerNotice.kind}`}
                role="status"
                style={{
                  marginTop: 10,
                  padding: '8px 12px',
                  borderRadius: 10,
                  border: '1px solid var(--border)',
                  background:
                    bannerNotice.kind === 'danger'
                      ? 'rgba(255, 92, 122, 0.14)'
                      : bannerNotice.kind === 'gate'
                        ? 'rgba(255, 182, 149, 0.12)'
                        : 'rgba(61, 220, 151, 0.10)',
                }}
              >
                {bannerNotice.message}
              </div>
            )}

            {(!compactConsole || consoleSuggestionsOpen) && (
              <div className="chips">
                {SUGGESTIONS.map((s) => (
                  <button key={s} type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => void launchIntent(s)}>
                    {s}
                  </button>
                ))}
              </div>
            )}
          </section>

          <Inspector
            run={activeRun}
            events={activeEvents}
            interpreted={activeInterpreted}
            originContext={runOriginContext}
            clarification={clarification}
            open={inspectorOpen}
            busy={intentBusy}
            canWrite={session.role === 'operator' || session.role === 'admin'}
            onToggle={() => setInspectorOpen((o) => !o)}
            onDismiss={() => {
              setActiveRun(null);
              setClarification(null);
              setBannerNotice(null);
            }}
            onRunSuggestedIntent={(prompt) => void launchIntent(prompt)}
            onApprove={() => void handleApproveRun()}
            onRetry={() => void handleRetryRun()}
            onCancel={() => void handleCancelRun()}
            onOpenActivity={() => navigate('/app/history')}
          />

          <div key={activeTab} className="page-surface">
            {activeTab === 'overview' && (
              <>
                <div className="page-head">
                  <p className="eyebrow">Overview</p>
                  <h1>Good day, {session.name.split(' ')[0]}</h1>
                  <p>
                    {session.workspace_name} · {session.role} · {overview?.period_label || 'Workspace metrics'}.
                  </p>
                </div>

                <div className="metrics">
                  <div className="metric">
                    <span>Total transactions</span>
                    <b>{overview ? overview.total_transactions.toLocaleString('en-IN') : '—'}</b>
                  </div>
                  <div className="metric">
                    <span>Failed transactions</span>
                    <b>
                      {overview
                        ? `${overview.failed_transactions.toLocaleString('en-IN')} (${overview.succeeded_rate_pct}% settled)`
                        : '—'}
                    </b>
                  </div>
                  <div className="metric">
                    <span>Failed without tickets</span>
                    <b>{overview ? overview.failed_without_tickets.toLocaleString('en-IN') : '—'}</b>
                  </div>
                  <div className="metric">
                    <span>Open support tickets</span>
                    <b>{overview ? overview.open_tickets.toLocaleString('en-IN') : '—'}</b>
                  </div>
                </div>

                <div className="services overview-links">
                  <article>
                    <button type="button" onClick={() => void launchIntent('Show failed payments.')}>
                      <Wallet size={16} />
                      <h3>Failed payments need attention</h3>
                      <p>Inspect failed transactions across the workspace.</p>
                    </button>
                  </article>
                  <article>
                    <button type="button" onClick={() => void launchIntent('Show open support tickets.')}>
                      <LifeBuoy size={16} />
                      <h3>Review open support tickets</h3>
                      <p>Open the Support queue filtered to active cases.</p>
                    </button>
                  </article>
                  <article>
                    <button type="button" onClick={() => void launchIntent("Prepare a report using last month's data.")}>
                      <FileBarChart size={16} />
                      <h3>Prepare last month’s report</h3>
                      <p>Aggregate the previous calendar month and export CSV.</p>
                    </button>
                  </article>
                  {session.role !== 'viewer' ? (
                    <article>
                      <button
                        type="button"
                        onClick={() =>
                          void launchIntent(
                            'Create support tickets for failed payments without tickets in the last 7 days.',
                          )
                        }
                      >
                        <Package size={16} />
                        <h3>Triage unresolved failures</h3>
                        <p>Review exact-scope failed payments from the last 7 days.</p>
                      </button>
                    </article>
                  ) : (
                    <article>
                      <button type="button" onClick={() => navigate('/app/products')}>
                        <Package size={16} />
                        <h3>Products catalogue</h3>
                        <p>Search and compare products side by side.</p>
                      </button>
                    </article>
                  )}
                </div>

                <div className="table" style={{ marginTop: 18 }}>
                  <table>
                    <thead>
                      <tr>
                        <th>Recent verified workflows</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {runList.length === 0 && (
                        <tr>
                          <td colSpan={2} className="empty">
                            No workflows recorded yet. Submit an objective in the intent console above.
                          </td>
                        </tr>
                      )}
                      {runList.slice(0, 5).map((r) => (
                        <tr key={r.id}>
                          <td>
                            <b>{objectiveTitle(r.intent.objective)}</b>
                            <div className="muted">“{r.intent.raw_text}”</div>
                          </td>
                          <td>
                            <span className={`pill ${runTone(r.status)}`}>{runLabel(r)}</span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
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
                totalCount={txTotalCount}
                selectedTransaction={selectedTransaction}
                detailOpen={detailOpen}
                filters={transactionFilters}
                page={txPage}
                loading={txLoading}
                error={txError}
                onPageChange={handleTxPageChange}
                onFiltersChange={handleTransactionFiltersChange}
                onSelectTransaction={handleSelectTransaction}
                onTicketCreated={refreshAfterWrite}
                onInvestigateWithIntent={handleInvestigateWithIntent}
                onOpenLinkedTicket={(tx) => void launchIntent(`Open the ticket linked to ${tx.reference}.`)}
              />
            )}

            {activeTab === 'tickets' && (
              <TicketsView
                role={session.role}
                tickets={tkList}
                statusFilter={ticketFilterStatus}
                searchQuery={ticketSearch}
                page={ticketPage}
                loading={tkLoading}
                highlightedTicketIds={highlightedTicketIds}
                selectedTicketId={selectedTicketId}
                onFilterChange={handleTicketFilterChange}
                onSearchChange={handleTicketSearchChange}
                onPageChange={handleTicketPageChange}
                onTicketUpdated={refreshAfterWrite}
                onSelectTicket={setSelectedTicketId}
                onViewLinkedPayment={(tk) =>
                  void launchIntent(
                    tk.transaction_reference
                      ? `Find why ${tk.transaction_reference} failed.`
                      : 'Show me the payment associated with this ticket.',
                  )
                }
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

            {activeTab === 'history' && <HistoryView runs={runList} actorDisplayName={session.name} />}
          </div>
        </div>
      </div>

      {palette && (
        <div className="palette-backdrop" onClick={() => setPalette(false)}>
          <div className="palette" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Command palette">
            <input
              autoFocus
              placeholder="Type an objective or jump to a service"
              value={intentQuery}
              onChange={(e) => setIntentQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  setPalette(false);
                  void launchIntent(intentQuery);
                }
                if (e.key === 'Escape') setPalette(false);
              }}
            />
            <ul>
              {SUGGESTIONS.filter((s) => !intentQuery || s.toLowerCase().includes(intentQuery.toLowerCase())).map(
                (s, i) => (
                  <li key={s}>
                    <button
                      type="button"
                      className={i === 0 ? 'active' : ''}
                      onClick={() => {
                        setPalette(false);
                        void launchIntent(s);
                      }}
                    >
                      {s}
                      <span className="mono">Enter</span>
                    </button>
                  </li>
                ),
              )}
              {NAV_ITEMS.map((item) => (
                <li key={item.id}>
                  <button
                    type="button"
                    onClick={() => {
                      navigate(item.path);
                      setPalette(false);
                    }}
                  >
                    Go to {item.label}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}

      {shortcuts && (
        <div className="drawer-backdrop center" onClick={() => setShortcuts(false)}>
          <div className="dialog" onClick={(e) => e.stopPropagation()}>
            <div className="inspector-head">
              <h2>Keyboard shortcuts</h2>
              <button type="button" onClick={() => setShortcuts(false)} aria-label="Close">
                <X size={16} />
              </button>
            </div>
            <p>
              <kbd>Ctrl</kbd>/<kbd>⌘</kbd> + <kbd>K</kbd> — command palette
            </p>
            <p>
              <kbd>/</kbd> — focus intent console
            </p>
            <p>
              <kbd>Enter</kbd> — run objective
            </p>
            <p>
              <kbd>Esc</kbd> — dismiss overlays
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
export default App;
