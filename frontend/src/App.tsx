import {
  Activity,
  ArrowRight,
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
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';

import { flushSync } from 'react-dom';

import { api } from './api';
import { clearStoredSession, getValidAccessToken, loadStoredSession } from './authSession';
import { HistoryView } from './components/HistoryView';
import { Inspector, type RunLifecycle } from './components/Inspector';
import { ProductsView } from './components/ProductsView';
import { OverviewPaymentMix } from './components/OverviewPaymentMix';
import { StudioOrbit } from './components/StudioOrbit';

const LandingPage = lazy(() =>
  import('./components/LandingPage').then((m) => ({ default: m.LandingPage })),
);
const AuthGate = lazy(() =>
  import('./components/AuthGate').then((m) => ({ default: m.AuthGate })),
);
import { ReportsView } from './components/ReportsView';
import { TicketsView } from './components/TicketsView';
import { TransactionsView } from './components/TransactionsView';
import { objectiveTitle, runLabel, runTone } from './lib/status';
import {
  clearDestinationHighlights,
  findRenderedDestination,
  resolveDestinationSelectors,
  scheduleDestinationFocus,
} from './lib/destinationFocus';
import type {
  ActivityFilters,
  IntentContext,
  MonthlyReport,
  NavTab,
  OverviewMetrics,
  ObjectiveReference,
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
  WorkspaceMember,
} from './types';
import { Logo } from './ui/Logo';
import { PointerGlow } from './ui/PointerGlow';
import { dispatchUiActions, type UiDispatchHandlers } from './uiDispatcher';

const NAV_ITEMS: { id: NavTab; label: string; path: string; icon: typeof Home }[] = [
  { id: 'overview', label: 'Overview', path: '/app/overview', icon: Home },
  { id: 'products', label: 'Products', path: '/app/products', icon: Package },
  { id: 'transactions', label: 'Payments', path: '/app/transactions', icon: Wallet },
  { id: 'tickets', label: 'Support', path: '/app/tickets', icon: LifeBuoy },
  { id: 'reports', label: 'Reports', path: '/app/reports', icon: FileBarChart },
  { id: 'history', label: 'Activity', path: '/app/history', icon: Activity },
];

const OVERVIEW_SUGGESTIONS = [
  { label: 'Investigate a payment', prompt: 'Show failed payments.', hint: 'Payments', icon: Wallet },
  { label: 'Compare three products', prompt: 'Compare three products.', hint: 'Products', icon: Package },
  { label: 'Prepare a monthly report', prompt: "Prepare a report using last month's data.", hint: 'Reports', icon: FileBarChart },
];

type DisplayReference = ObjectiveReference & { label: string };

function paymentReference(payment: Transaction): DisplayReference {
  return { kind: 'payment', record_id: payment.id, observed_at: new Date().toISOString(), label: payment.reference };
}

function ticketReference(ticket: Ticket): DisplayReference {
  return { kind: 'ticket', record_id: ticket.id, observed_at: new Date().toISOString(), label: ticket.transaction_reference || 'Selected ticket' };
}

function getContextualSuggestions(
  tab: NavTab,
  role: SessionUser['role'],
  payment: Transaction | null,
  ticket: Ticket | null,
  selectedProductCount: number,
  hasReport: boolean,
  referenceEnabled: boolean,
): string[] {
  if (tab === 'transactions' && payment) {
    const suggestions = [
      payment.status === 'failed' ? 'Find why ' + payment.reference + ' failed.' : 'Inspect payment ' + payment.reference + '.',
    ];
    if (payment.ticket_id) suggestions.push('Open the ticket linked to ' + payment.reference + '.');
    if (role !== 'viewer' && !payment.ticket_id && payment.status === 'failed') {
      suggestions.push('Create a support ticket for ' + payment.reference + '.');
    }
    return suggestions;
  }
  if (tab === 'tickets') {
    const suggestions = ['Show open support tickets.'];
    if (ticket?.transaction_reference) suggestions.push('Inspect payment ' + ticket.transaction_reference + '.');
    if (ticket?.status === 'open' && role !== 'viewer') {
      suggestions.push('Resolve ticket ' + ticket.id + '.');
    }
    return suggestions;
  }
  if (tab === 'products' && selectedProductCount >= 2 && referenceEnabled) {
    return [selectedProductCount === 3 ? 'Compare these three products.' : 'Compare these two products.'];
  }
  if (tab === 'reports') {
    return hasReport && referenceEnabled
      ? ['Export this report.', "Prepare a report using last month's data."]
      : ["Prepare a report using last month's data."];
  }
  if (tab === 'history') return ['Show my activity today.', 'Show my completed workflows today.'];
  return OVERVIEW_SUGGESTIONS.map(({ prompt }) => prompt);
}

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
  const [serviceError, setServiceError] = useState<{ tab: NavTab; message: string } | null>(null);
  const [reloadService, setReloadService] = useState(0);
  const [products, setProducts] = useState<Product[] | null>(null);
  const [tickets, setTickets] = useState<Ticket[] | null>(null);
  const [runs, setRuns] = useState<RunRecord[] | null>(null);
  const [activityTotalCount, setActivityTotalCount] = useState<number | null>(null);
  const [activityPage, setActivityPage] = useState(0);
  const [activityLoading, setActivityLoading] = useState(false);
  const [activityFilters, setActivityFilters] = useState<ActivityFilters>({
    scope: 'self',
    status: 'all',
    source: 'all',
    actorId: '',
    search: '',
    dateFrom: '',
    dateTo: '',
  });
  const [workspaceMembers, setWorkspaceMembers] = useState<WorkspaceMember[]>([]);

  const [selectedTransaction, setSelectedTransaction] = useState<Transaction | null>(null);
  const [detailOpen, setDetailOpen] = useState(false);
  const [transactionFilters, setTransactionFilters] = useState<TransactionFilters>({
    status: 'all',
    search: '',
    minAmountInr: '',
    dateFrom: '',
    dateTo: '',
  });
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
  const [referenceEnabled, setReferenceEnabled] = useState(true);
  const [objectiveReference, setObjectiveReference] = useState<DisplayReference | null>(null);
  const paymentObservedAtRef = useRef<string | null>(null);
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
  const [lifecycle, setLifecycle] = useState<RunLifecycle>('idle');
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [activeRun, setActiveRun] = useState<RunRecord | null>(null);
  const [activeEvents, setActiveEvents] = useState<RunEvent[]>([]);
  const [activeInterpreted, setActiveInterpreted] = useState<StructuredIntent | null>(null);
  const [runOriginContext, setRunOriginContext] = useState<IntentContext | null>(null);
  const [clarification, setClarification] = useState<{ question: string; type?: string | null } | null>(null);
  const [bannerNotice, setBannerNotice] = useState<{ kind: 'info' | 'gate' | 'danger'; message: string } | null>(null);
  const intentInputRef = useRef<HTMLInputElement>(null);
  const accountMenuRef = useRef<HTMLDivElement>(null);
  const attemptSeqRef = useRef(0);
  const txReqSeqRef = useRef(0);
  const runsReqSeqRef = useRef(0);
  const ticketsReqSeqRef = useRef(0);
  const productsReqSeqRef = useRef(0);
  const catalogueLoadedRef = useRef(false);
  const focusSeqRef = useRef(0);
  const cancelFocusRef = useRef<(() => void) | null>(null);

  const cancelPendingDestinationFocus = useCallback(() => {
    focusSeqRef.current += 1;
    cancelFocusRef.current?.();
    cancelFocusRef.current = null;
    clearDestinationHighlights();
  }, []);

  const triggerDestinationFocus = useCallback(
    (
      route: string,
      input: Parameters<typeof resolveDestinationSelectors>[0],
      attemptId?: number,
    ) => {
      const { selectors, highlightAllSelector } = resolveDestinationSelectors(input);
      if (selectors.length === 0) return;
      cancelPendingDestinationFocus();
      const focusId = ++focusSeqRef.current;
      cancelFocusRef.current = scheduleDestinationFocus(
        {
          id: focusId,
          route,
          selectors,
          highlightAllSelector,
        },
        {
          isCancelled: () =>
            focusSeqRef.current !== focusId ||
            (attemptId !== undefined && attemptSeqRef.current !== attemptId),
        },
      );
    },
    [cancelPendingDestinationFocus],
  );

  const activeTab = useMemo(() => tabFromPath(pathname), [pathname]);

  useEffect(() => {
    // Never carry objective references or reusable selections to a different session scope.
    setObjectiveReference(null);
    setReferenceEnabled(true);
    setSelectedTransaction(null);
    setDetailOpen(false);
    setSelectedTicketId(null);
    setSelectedProductIds([]);
    setComparisonOpen(false);
    setReport(null);
    setReportDateFrom('');
    setReportDateTo('');
    setLastCreatedTicketIds([]);
    setActiveIntentFilters({});
    setRunOriginContext(null);
    setActiveRun(null);
    setActiveEvents([]);
    setActiveInterpreted(null);
    setLifecycle('idle');
    paymentObservedAtRef.current = null;
  }, [session?.user_id, session?.workspace_id]);

  useEffect(() => {
    if (!objectiveReference) return;
    const expiresAt = Date.parse(objectiveReference.observed_at) + 15 * 60 * 1000;
    const timer = window.setTimeout(() => {
      setObjectiveReference((current) => current === objectiveReference ? null : current);
    }, Math.max(0, expiresAt - Date.now()));
    return () => window.clearTimeout(timer);
  }, [objectiveReference]);

  const navigate = useCallback((nextPath: string) => {
    if (window.location.pathname !== nextPath) {
      cancelPendingDestinationFocus();
      window.history.pushState({}, '', nextPath);
      window.scrollTo({ top: 0, behavior: 'instant' });
    }
    setPathname(nextPath);
    setMobileNav(false);
    setServiceError(null);
    setAccountMenu(false);
    setInspectorOpen(false);
    if (!nextPath.startsWith('/app/transactions')) {
      setDetailOpen(false);
    }
    if (!nextPath.startsWith('/app/tickets')) {
      setSelectedTicketId(null);
    }
    setBannerNotice((prev) => (prev?.kind === 'info' ? null : prev));
  }, [cancelPendingDestinationFocus]);

  const navigateFromUser = useCallback(
    (nextPath: string) => {
      attemptSeqRef.current += 1;
      setIntentBusy(false);
      setLifecycle((current) => ['interpreting', 'planning', 'executing'].includes(current) ? 'idle' : current);
      cancelPendingDestinationFocus();
      navigate(nextPath);
    },
    [cancelPendingDestinationFocus, navigate],
  );

  useEffect(() => {
    const onPop = () => {
      attemptSeqRef.current += 1;
      setIntentBusy(false);
      setLifecycle((current) => ['interpreting', 'planning', 'executing'].includes(current) ? 'idle' : current);
      cancelPendingDestinationFocus();
      setPathname(window.location.pathname || '/');
    };
    window.addEventListener('popstate', onPop);
    return () => {
      window.removeEventListener('popstate', onPop);
      cancelFocusRef.current?.();
    };
  }, [cancelPendingDestinationFocus]);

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

  // Collapse account menu on outside pointer click
  useEffect(() => {
    if (!accountMenu) return;
    const onPointerDown = (e: PointerEvent) => {
      if (accountMenuRef.current && !accountMenuRef.current.contains(e.target as Node)) {
        setAccountMenu(false);
      }
    };
    document.addEventListener('pointerdown', onPointerDown);
    return () => document.removeEventListener('pointerdown', onPointerDown);
  }, [accountMenu]);

  const restoreSession = useCallback(async () => {
    setAuthChecking(true);
    setAuthError(null);
    try {
      const token = await getValidAccessToken();
      setSession(token ? await api.getMe() : null);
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

  useEffect(() => {
    if (authChecking) return;
    if (pathname.startsWith('/app') && !session) {
      setReturnTo(pathname);
      navigate('/login');
    } else if (pathname === '/login' && session) {
      setReturnTo('/app/overview');
      navigate(returnTo);
    }
  }, [authChecking, navigate, pathname, returnTo, session]);

  // Lazy route-scoped data loading
  useEffect(() => {
    if (!session || !pathname.startsWith('/app')) return;
    const tab = tabFromPath(pathname);
    const tasks: Promise<unknown>[] = [];

    if (tab === 'overview' && overview === null) {
      tasks.push(api.getOverview(180).then((r) => setOverview(r)));
    }
    if (tab === 'transactions' && transactions === null && txReqSeqRef.current === 0) {
      const requestId = ++txReqSeqRef.current;
      setTxLoading(true);
      const minMinor = transactionFilters.minAmountInr?.trim()
        ? Math.round(Number(transactionFilters.minAmountInr) * 100)
        : undefined;
      tasks.push(
        api
          .listTransactions(undefined, {
            limit: 50,
            offset: txPage * 50,
            status: transactionFilters.status !== 'all' ? transactionFilters.status : undefined,
            search: transactionFilters.search.trim() || undefined,
            min_amount_minor: minMinor !== undefined && !Number.isNaN(minMinor) ? minMinor : undefined,
            from: transactionFilters.dateFrom || undefined,
            to: transactionFilters.dateTo || undefined,
          })
          .then((r) => {
            if (txReqSeqRef.current !== requestId) return;
            setTransactions(r.items);
            setTxTotalCount(r.total_count ?? r.items.length);
          })
          .catch((error: Error) => {
            if (txReqSeqRef.current === requestId) setTxError(error.message);
            throw error;
          })
          .finally(() => {
            if (txReqSeqRef.current === requestId) setTxLoading(false);
          }),
      );
    }
    if (tab === 'products' && !catalogueLoadedRef.current) {
      const requestId = ++productsReqSeqRef.current;
      tasks.push(api.listProducts(undefined, { limit: 50 }).then((result) => {
        if (productsReqSeqRef.current !== requestId) return;
        catalogueLoadedRef.current = true;
        const catalogueIds = new Set(result.items.map((product) => product.id));
        setProducts((previous) => [
          ...result.items,
          ...(previous || []).filter((product) => !catalogueIds.has(product.id)),
        ]);
      }));
    }
    if (tab === 'tickets' && tickets === null) {
      const requestId = ++ticketsReqSeqRef.current;
      setTkLoading(true);
      tasks.push(
        api
          .listTickets(undefined, { limit: 50, offset: ticketPage * 50 })
          .then((r) => {
            if (ticketsReqSeqRef.current === requestId) setTickets(r.items);
          })
          .finally(() => {
            if (ticketsReqSeqRef.current === requestId) setTkLoading(false);
          }),
      );
    }
    if ((tab === 'overview' || tab === 'history') && runs === null) {
      const requestId = ++runsReqSeqRef.current;
      setActivityLoading(true);
      const effScope = session.role === 'admin' ? activityFilters.scope : 'self';
      tasks.push(
        api
          .listRuns(undefined, {
            limit: tab === 'history' ? 25 : 20,
            offset: tab === 'history' ? activityPage * 25 : 0,
            scope: effScope,
            actor_id: activityFilters.actorId || undefined,
            status: activityFilters.status !== 'all' ? activityFilters.status : undefined,
            source: activityFilters.source !== 'all' ? activityFilters.source : undefined,
            search: activityFilters.search.trim() || undefined,
          })
          .then((r) => {
            if (runsReqSeqRef.current !== requestId) return;
            setRuns(r.items);
            setActivityTotalCount(r.total_count ?? r.items.length);
          })
          .finally(() => {
            if (runsReqSeqRef.current === requestId) setActivityLoading(false);
          }),
      );
    }
    if (tab === 'history' && session.role === 'admin' && workspaceMembers.length === 0) {
      tasks.push(api.listWorkspaceMembers().then((r) => setWorkspaceMembers(r.items)));
    }

    if (tasks.length > 0) {
      void Promise.all(tasks).catch((err: unknown) => {
        if (err instanceof Error && err.message.toLowerCase().includes('unauthorized')) {
          clearStoredSession();
          setSession(null);
          navigate('/login');
        } else if (tab !== 'transactions' && window.location.pathname === pathname) {
          setServiceError({ tab, message: err instanceof Error ? err.message : 'Unable to load workspace data.' });
        }
      });
    }
  }, [session, pathname, overview, transactions, products, tickets, runs, navigate, reloadService]);

  const refreshAfterWrite = useCallback(async () => {
    const tasks: Promise<unknown>[] = [];
    if (overview !== null) {
      tasks.push(api.getOverview(180).then((r) => setOverview(r)));
    }
    if (transactions !== null) {
      const minMinor = transactionFilters.minAmountInr?.trim()
        ? Math.round(Number(transactionFilters.minAmountInr) * 100)
        : undefined;
      tasks.push(
        api
          .listTransactions(undefined, {
            limit: 50,
            offset: txPage * 50,
            status: transactionFilters.status !== 'all' ? transactionFilters.status : undefined,
            search: transactionFilters.search.trim() || undefined,
            min_amount_minor: minMinor !== undefined && !Number.isNaN(minMinor) ? minMinor : undefined,
            from: transactionFilters.dateFrom || undefined,
            to: transactionFilters.dateTo || undefined,
          })
          .then((r) => {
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
    if (runs !== null && session) {
      const effScope = session.role === 'admin' ? activityFilters.scope : 'self';
      tasks.push(
        api
          .listRuns(undefined, {
            limit: 25,
            offset: activityPage * 25,
            scope: effScope,
            actor_id: activityFilters.actorId || undefined,
            status: activityFilters.status !== 'all' ? activityFilters.status : undefined,
            source: activityFilters.source !== 'all' ? activityFilters.source : undefined,
            search: activityFilters.search.trim() || undefined,
          })
          .then((r) => {
            setRuns(r.items);
            setActivityTotalCount(r.total_count ?? r.items.length);
          }),
      );
    }
    await Promise.all(tasks);
  }, [overview, transactions, tickets, runs, session, txPage, transactionFilters, ticketPage, ticketFilterStatus, ticketSearch, activityPage, activityFilters]);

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
    paymentObservedAtRef.current = tx ? new Date().toISOString() : null;
    setSelectedTransaction(tx);
    setDetailOpen(openDetail);
  }, []);

  const fetchTransactionsPage = useCallback(
    async (page: number, nextFilters: TransactionFilters) => {
      if (!session) return;
      const reqId = ++txReqSeqRef.current;
      setTxLoading(true);
      setTxError(null);
      const minMinor = nextFilters.minAmountInr?.trim() ? Math.round(Number(nextFilters.minAmountInr) * 100) : undefined;
      try {
        const res = await api.listTransactions(undefined, {
          limit: 50,
          offset: page * 50,
          status: nextFilters.status !== 'all' ? nextFilters.status : undefined,
          search: nextFilters.search.trim() || undefined,
          min_amount_minor: minMinor !== undefined && !Number.isNaN(minMinor) ? minMinor : undefined,
          from: nextFilters.dateFrom || undefined,
          to: nextFilters.dateTo || undefined,
        });
        if (txReqSeqRef.current !== reqId) return;
        setTransactions(res.items);
        setTxTotalCount(res.total_count ?? res.items.length);
      } catch (err: unknown) {
        if (txReqSeqRef.current !== reqId) return;
        setTxError(err instanceof Error ? err.message : 'Unable to load transactions.');
      } finally {
        if (txReqSeqRef.current === reqId) {
          setTxLoading(false);
        }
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

  const navigateToPaymentsWithFilters = useCallback(
    (nextFilters: TransactionFilters) => {
      setSelectedTransaction(null);
      setDetailOpen(false);
      setTransactionFilters(nextFilters);
      setTxPage(0);
      void fetchTransactionsPage(0, nextFilters);
      navigate('/app/transactions');
    },
    [fetchTransactionsPage, navigate],
  );

  const fetchTicketsPage = useCallback(
    async (page: number, nextStatus: 'all' | 'open' | 'resolved', nextSearch: string) => {
      if (!session) return;
      const requestId = ++ticketsReqSeqRef.current;
      setTkLoading(true);
      setServiceError(null);
      try {
        const res = await api.listTickets(undefined, {
          limit: 50,
          offset: page * 50,
          status: nextStatus !== 'all' ? nextStatus : undefined,
          search: nextSearch.trim() || undefined,
        });
        if (ticketsReqSeqRef.current === requestId) setTickets(res.items);
      } catch (error: unknown) {
        if (ticketsReqSeqRef.current === requestId) {
          setServiceError({ tab: 'tickets', message: error instanceof Error ? error.message : 'Unable to load tickets.' });
        }
      } finally {
        if (ticketsReqSeqRef.current === requestId) setTkLoading(false);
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

  const fetchRunsPage = useCallback(
    async (page: number, nextFilters: ActivityFilters) => {
      if (!session) return;
      const reqId = ++runsReqSeqRef.current;
      setActivityLoading(true);
      setServiceError(null);
      const effScope = session.role === 'admin' ? nextFilters.scope : 'self';
      let toIso: string | undefined;
      if (nextFilters.dateTo) {
        const d = new Date(`${nextFilters.dateTo}T00:00:00Z`);
        d.setUTCDate(d.getUTCDate() + 1);
        toIso = `${d.toISOString().slice(0, 10)}T00:00:00+00:00`;
      }
      try {
        const res = await api.listRuns(undefined, {
          limit: 25,
          offset: page * 25,
          scope: effScope,
          actor_id: effScope === 'workspace' && nextFilters.actorId ? nextFilters.actorId : undefined,
          status: nextFilters.status !== 'all' ? nextFilters.status : undefined,
          source: nextFilters.source !== 'all' ? nextFilters.source : undefined,
          search: nextFilters.search.trim() || undefined,
          from: nextFilters.dateFrom ? `${nextFilters.dateFrom}T00:00:00+00:00` : undefined,
          to: toIso,
        });
        if (runsReqSeqRef.current !== reqId) return;
        setRuns(res.items);
        setActivityTotalCount(res.total_count ?? res.items.length);
      } catch (error: unknown) {
        if (runsReqSeqRef.current === reqId) {
          setServiceError({ tab: 'history', message: error instanceof Error ? error.message : 'Unable to load activity.' });
        }
      } finally {
        if (runsReqSeqRef.current === reqId) {
          setActivityLoading(false);
        }
      }
    },
    [session],
  );

  const handleActivityFiltersChange = useCallback(
    (next: ActivityFilters) => {
      setActivityFilters(next);
      setActivityPage(0);
      void fetchRunsPage(0, next);
    },
    [fetchRunsPage],
  );

  const handleActivityPageChange = useCallback(
    (nextPage: number) => {
      const clamped = Math.max(0, nextPage);
      setActivityPage(clamped);
      void fetchRunsPage(clamped, activityFilters);
    },
    [fetchRunsPage, activityFilters],
  );

  const dispatchHandlers: UiDispatchHandlers = useMemo(
    () => ({
      navigate,
      setSelectedTransaction: handleSelectTransaction,
      setTransactionFilters: (next) => {
        setTransactionFilters(next);
        setTxPage(0);
      },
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
      setActivityFilters: (partial) => {
        setActivityFilters((prev) => ({ ...prev, ...partial }));
        setActivityPage(0);
      },
    }),
    [navigate, handleSelectTransaction],
  );

  const applyCompletedRun = useCallback(
    async (run: RunRecord, events: RunEvent[], interpreted: StructuredIntent | null, attemptId: number) => {
      if (attemptSeqRef.current !== attemptId) return;
      setActiveRun(run);
      setActiveEvents(events);
      if (run.status !== 'completed') {
        setLifecycle('failed');
        setBannerNotice({ kind: 'danger', message: 'Workflow did not complete. Review the execution details.' });
        setInspectorOpen(true);
        return;
      }
      const objective = interpreted?.objective || run.intent.objective;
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
      const resolvedTicket = (run.result?.ticket || null) as Ticket | null;
      const activityRunsResult = (run.result?.activity_runs || null) as RunRecord[] | null;
      const activityTotalResult = typeof run.result?.activity_total === 'number' ? run.result.activity_total : null;

      // Commit the route, filters and server-provided results together before inspecting the DOM.
      const outcome = flushSync(() => {
        if (createdTickets.length > 0 || filteredTickets || resolvedTicket) {
          ticketsReqSeqRef.current += 1;
          setTkLoading(false);
          setTicketPage(0);
        }
        if (createdTickets.length > 0) {
          setLastCreatedTicketIds(createdTickets.map((t) => t.id));
          setTickets((prev) => {
            const existingIds = new Set((prev || []).map((t) => t.id));
            const fresh = createdTickets.filter((t) => !existingIds.has(t.id));
            return [...fresh, ...(prev || [])];
          });
        }

        if (objective === 'filter_payments') {
          if (Array.isArray(filteredTxs)) {
            txReqSeqRef.current += 1;
            setTxLoading(false);
            setTxError(null);
            setTransactions(filteredTxs);
            setTxTotalCount(filteredTxs.length);
            setTxPage(0);
          }
          setSelectedTransaction(null);
          setDetailOpen(false);
          setActiveIntentFilters({
            ...(interpreted?.filters || {}),
            ...(interpreted?.time_range_days ? { time_range_days: interpreted.time_range_days } : {}),
          });
        } else if (objective === 'list_tickets' && Array.isArray(filteredTickets)) {
          setTickets(filteredTickets);
          setTicketPage(0);
        } else if (objective === 'open_linked_ticket' && Array.isArray(filteredTickets)) {
          setTickets(filteredTickets);
          setTicketPage(0);
          if (linkedTicket) setSelectedTicketId(linkedTicket.id);
        } else if (objective === 'triage_failed_payments' && createdTickets.length > 0) {
          setActiveIntentFilters({});
        } else if (objective === 'query_activity' && Array.isArray(activityRunsResult)) {
          runsReqSeqRef.current += 1;
          setActivityLoading(false);
          setRuns(activityRunsResult);
          setActivityTotalCount(activityTotalResult ?? activityRunsResult.length);
          setActivityPage(0);
        }

        if (objective === 'investigate_payment' && mergedTx) {
          txReqSeqRef.current += 1;
          setTxLoading(false);
          setTxError(null);
        }
        if (resolvedTicket) {
          setTickets((previous) => [resolvedTicket, ...(previous || []).filter((ticket) => ticket.id !== resolvedTicket.id)]);
        }
        if (comparison?.products) {
          const results = comparison.products;
          const resultIds = new Set(results.map((product) => product.id));
          setProducts((previous) => [
            ...results,
            ...(previous || []).filter((item) => !resultIds.has(item.id)),
          ]);
        }
        const dispatched = uiActions.length > 0 ? dispatchUiActions(
          uiActions,
          { fetchedTx: mergedTx, comparedProducts: comparison?.products, report: rep },
          pathname,
          selectedTransaction?.id ?? null,
          detailOpen,
          dispatchHandlers,
        ) : null;
        if (resolvedTicket) {
          setSelectedTicketId(resolvedTicket.id);
          setTicketFilterStatus('all');
          setTicketSearch('');
        }
        return dispatched;
      });

      if (outcome) {
        setLifecycle('executing');
        const ticketSelection = uiActions.find((action) => action.type === 'SELECT_TICKETS')?.params;
        const selectedTicket = resolvedTicket?.id ?? (typeof ticketSelection?.selected_ticket_id === 'string' ? ticketSelection.selected_ticket_id : null);
        const ticketIds = Array.isArray(ticketSelection?.ticket_ids)
          ? ticketSelection.ticket_ids.filter((id): id is string => typeof id === 'string')
          : [];
        const destination = {
          objective,
          targetService: interpreted?.target_service || run.intent.target_service,
          txReference: mergedTx?.reference || interpreted?.transaction_reference,
          selectedTicketId: selectedTicket,
          ticketIds,
        };
        const { selectors } = resolveDestinationSelectors(destination);
        const routeVerified = window.location.pathname === outcome.finalRoute;
        if (!routeVerified || !findRenderedDestination(selectors) || outcome.confirmedActions.length !== uiActions.length) {
          throw new Error('The workspace could not verify the requested destination. Open the workflow details to review the outcome.');
        }

        triggerDestinationFocus(outcome.finalRoute, destination, attemptId);
        if (outcome.confirmedActions.length > 0) {
          const ackRes = await api.acknowledgeUiActions(run.id, {
            confirmed_actions: outcome.confirmedActions,
            route: outcome.finalRoute,
            selected_transaction_id: outcome.selectedTransactionId,
            detail_open: outcome.detailOpen,
          });
          if (attemptSeqRef.current !== attemptId) return;
          setActiveRun(ackRes.run);
          setActiveEvents(ackRes.events);
        }
        setLifecycle(run.plan.status === 'no_op_satisfied' ? 'already_satisfied' : 'verified');
        const stepCount = run.plan.steps.length;
        setBannerNotice({ kind: 'info', message: 'Completed in ' + stepCount + ' step' + (stepCount === 1 ? '.' : 's.') });
        const exportAction = uiActions.find((action) => action.type === 'OPEN_REPORT' && Boolean(action.params?.export_csv));
        if (exportAction && rep) {
          void api.downloadMonthlyCsv({ from: rep.date_from, to: rep.date_to }).catch(() => {
            if (attemptSeqRef.current === attemptId) {
              setBannerNotice({ kind: 'danger', message: 'The report is ready. CSV download failed.' });
            }
          });
        }
      } else if (run.plan.status === 'no_op_satisfied') {
        if (mergedTx) {
          flushSync(() => dispatchHandlers.setSelectedTransaction(mergedTx, true));
        }
        if (objective === 'investigate_payment' && pathname === '/app/transactions') {
          triggerDestinationFocus(pathname, { objective, txReference: mergedTx?.reference || selectedTransaction?.reference }, attemptId);
        }
        setLifecycle('already_satisfied');
        setBannerNotice({
          kind: 'info',
          message: String(run.result?.message || run.plan.reason || 'Objective already satisfied.'),
        });
      } else if (interpreted?.objective === 'investigate_payment' && mergedTx) {
        flushSync(() => dispatchHandlers.setSelectedTransaction(mergedTx, true));
        setLifecycle('verified');
        setBannerNotice({
          kind: 'info',
          message: `${mergedTx.reference} (${mergedTx.failure_code || mergedTx.status}) verified in Payments (0 extra steps needed).`,
        });
        triggerDestinationFocus(
          window.location.pathname,
          {
            objective: 'investigate_payment',
            targetService: 'transactions',
            txReference: mergedTx.reference,
          },
          attemptId,
        );
      } else {
        setLifecycle('verified');
      }

      if (referenceEnabled) {
        const ticket = resolvedTicket ?? (objective === 'open_linked_ticket' ? linkedTicket : null)
          ?? (createdTickets.length === 1 ? createdTickets[0] : null);
        if (ticket) {
          setObjectiveReference(ticketReference(ticket));
        } else if (mergedTx && (objective === 'investigate_payment' || objective === 'open_linked_ticket')) {
          setObjectiveReference(paymentReference(mergedTx));
        }
      }
      if (resolvedTicket && !outcome && pathname === '/app/tickets') {
        triggerDestinationFocus(pathname, { objective, selectedTicketId: resolvedTicket.id }, attemptId);
      }

      if (createdTickets.length > 0 || objective === 'resolve_ticket') {
        // The workflow already supplied the focused records. Refresh the overview separately.
        if (overview !== null) {
          void api.getOverview(180).then((result) => {
            if (attemptSeqRef.current === attemptId) setOverview(result);
          }).catch(() => {
            if (attemptSeqRef.current === attemptId) setOverview(null);
          });
        }
      } else if (runs !== null && interpreted?.objective !== 'query_activity') {
        void fetchRunsPage(activityPage, activityFilters);
      }
    },
    [activityFilters, activityPage, detailOpen, dispatchHandlers, fetchRunsPage, overview, pathname, referenceEnabled, runs, selectedTransaction?.id, selectedTransaction?.reference, triggerDestinationFocus],
  );

  const launchIntent = useCallback(
    async (rawText: string) => {
      const trimmed = rawText.trim();
      if (!trimmed || intentBusy) return;
      cancelPendingDestinationFocus();
      const attemptId = ++attemptSeqRef.current;
      setIntentQuery(trimmed);
      setIntentBusy(true);
      setActiveRun(null);
      setActiveEvents([]);
      setActiveInterpreted(null);
      setClarification(null);
      setBannerNotice(null);
      setLifecycle('interpreting');

      const ctx: IntentContext = {
        current_view: activeTab === 'transactions' && detailOpen && selectedTransaction ? 'transaction_detail' : activeTab,
        transaction_id: activeTab === 'transactions' ? selectedTransaction?.id ?? null : null,
        transaction_reference: activeTab === 'transactions' ? selectedTransaction?.reference ?? null : null,
        loaded_transactions: activeTab === 'transactions' && transactions !== null,
        context_loaded_at: paymentObservedAtRef.current ?? undefined,
        use_objective_reference: referenceEnabled,
        objective_reference: referenceEnabled && objectiveReference ? {
          kind: objectiveReference.kind,
          record_id: objectiveReference.record_id,
          observed_at: objectiveReference.observed_at,
        } : null,
        product_ids: activeTab === 'products' ? selectedProductIds : [],
        report_date_from: activeTab === 'reports' && reportDateFrom ? reportDateFrom : undefined,
        report_date_to: activeTab === 'reports' && reportDateTo ? reportDateTo : undefined,
        active_filters: activeIntentFilters,
        last_created_ticket_ids: lastCreatedTicketIds,
        selected_ticket_id: activeTab === 'tickets' ? selectedTicketId : null,
      };
      setRunOriginContext(ctx);
      setInspectorOpen(false);

      try {
        const interpreted = await api.interpretIntent(undefined, trimmed, ctx);
        if (attemptSeqRef.current !== attemptId) return;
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
          setLifecycle(msg.toLowerCase().includes('not found') ? 'not_found' : 'clarification');
          setClarification({ question: msg, type: interpreted.clarification_type });
          setBannerNotice({ kind: 'gate', message: msg });
          setInspectorOpen(true);
          return;
        }

        if (interpreted.objective === 'unsupported') {
          const msg = interpreted.unsupported_reason || 'This request is outside the supported workspace actions.';
          setLifecycle('blocked');
          setBannerNotice({ kind: 'danger', message: msg });
          setInspectorOpen(true);
          return;
        }

        setLifecycle('planning');
        const planned = await api.planRun(undefined, interpreted, ctx, true, false);
        if (attemptSeqRef.current !== attemptId) return;
        const { run, events } = planned;
        setActiveRun(run);
        setActiveEvents(events);

        if (run.status === 'blocked') {
          setLifecycle('blocked');
          setBannerNotice({
            kind: 'danger',
            message: run.plan.reason || 'You do not have permission for this workflow.',
          });
          setInspectorOpen(true);
          return;
        }

        if (run.plan.requires_approval && run.status === 'planned') {
          setLifecycle('awaiting_approval');
          setBannerNotice({
            kind: 'gate',
            message: `Approval required for ${run.plan.proposed_targets?.length || 0} record(s). Review scope in the inspector.`,
          });
          setInspectorOpen(true);
          return;
        }

        await applyCompletedRun(run, events, interpreted, attemptId);
      } catch (err: unknown) {
        if (attemptSeqRef.current !== attemptId) return;
        setLifecycle('failed');
        setBannerNotice({
          kind: 'danger',
          message: err instanceof Error ? err.message : 'Workflow failed.',
        });
        setInspectorOpen(true);
      } finally {
        if (attemptSeqRef.current === attemptId) {
          setIntentBusy(false);
        }
      }
    },
    [
      objectiveReference,
      referenceEnabled,
      activeIntentFilters,
      activeTab,
      applyCompletedRun,
      detailOpen,
      dispatchHandlers,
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
    const attemptId = ++attemptSeqRef.current;
    setIntentBusy(true);
    setLifecycle('executing');
    try {
      const res = await api.approveAndExecuteRun(undefined, activeRun.id);
      await applyCompletedRun(res.run, res.events, activeInterpreted, attemptId);
    } catch (err) {
      if (attemptSeqRef.current !== attemptId) return;
      setLifecycle('failed');
      setBannerNotice({ kind: 'danger', message: err instanceof Error ? err.message : 'Approval execution failed.' });
      setInspectorOpen(true);
    } finally {
      if (attemptSeqRef.current === attemptId) setIntentBusy(false);
    }
  }, [activeInterpreted, activeRun, applyCompletedRun, intentBusy]);

  const handleRetryRun = useCallback(async () => {
    if (!activeRun || intentBusy) return;
    const attemptId = ++attemptSeqRef.current;
    setIntentBusy(true);
    setLifecycle('executing');
    try {
      const res = await api.executeRun(undefined, activeRun.id, false);
      await applyCompletedRun(res.run, res.events, activeInterpreted, attemptId);
    } catch (err) {
      if (attemptSeqRef.current !== attemptId) return;
      setLifecycle('failed');
      setBannerNotice({ kind: 'danger', message: err instanceof Error ? err.message : 'Retry failed.' });
      setInspectorOpen(true);
    } finally {
      if (attemptSeqRef.current === attemptId) setIntentBusy(false);
    }
  }, [activeInterpreted, activeRun, applyCompletedRun, intentBusy]);

  const handleCancelRun = useCallback(async () => {
    if (!activeRun || intentBusy) return;
    setIntentBusy(true);
    try {
      const res = await api.cancelRun(activeRun.id);
      if (res.run.status !== 'cancelled') {
        setBannerNotice({ kind: 'danger', message: 'The workflow has already left the approval stage.' });
        return;
      }
      setActiveRun(res.run);
      setActiveEvents(res.events);
      setLifecycle('cancelled');
      setBannerNotice({ kind: 'info', message: 'Approval cancelled. No writes executed.' });
      if (runs !== null) {
        void fetchRunsPage(activityPage, activityFilters);
      }
    } catch (error) {
      setBannerNotice({ kind: 'danger', message: error instanceof Error ? error.message : 'Cancellation could not be confirmed.' });
    } finally {
      setIntentBusy(false);
    }
  }, [activeRun, activityFilters, activityPage, fetchRunsPage, intentBusy, runs]);

  function handleLogout() {
    attemptSeqRef.current += 1;
    txReqSeqRef.current = 0;
    runsReqSeqRef.current += 1;
    ticketsReqSeqRef.current += 1;
    productsReqSeqRef.current += 1;
    catalogueLoadedRef.current = false;
    cancelPendingDestinationFocus();
    setAccountMenu(false);
    clearStoredSession();
    setSession(null);
    setOverview(null);
    setTransactions(null);
    setTxTotalCount(null);
    setProducts(null);
    setTickets(null);
    setRuns(null);
    setActivityTotalCount(null);
    setActivityPage(0);
    setWorkspaceMembers([]);
    setActivityFilters({ scope: 'self', status: 'all', source: 'all', actorId: '', search: '', dateFrom: '', dateTo: '' });
    setSelectedTransaction(null);
    setDetailOpen(false);
    setTransactionFilters({ status: 'all', search: '', minAmountInr: '', dateFrom: '', dateTo: '' });
    setTxPage(0);
    setSelectedProductIds([]);
    setComparisonOpen(false);
    setReport(null);
    setReportDateFrom('');
    setReportDateTo('');
    setActiveRun(null);
    setActiveEvents([]);
    setActiveInterpreted(null);
    setRunOriginContext(null);
    setClarification(null);
    setBannerNotice(null);
    setLifecycle('idle');
    setLastCreatedTicketIds([]);
    setActiveIntentFilters({});
    setSelectedTicketId(null);
    setObjectiveReference(null);
    setReferenceEnabled(true);
    paymentObservedAtRef.current = null;
    setTicketSearch('');
    setTicketPage(0);
    navigate('/');
  }

  function suggestIntent(prompt: string) {
    setIntentQuery(prompt);
    intentInputRef.current?.focus();
  }

  function handleInvestigateWithIntent(tx: Transaction) {
    handleSelectTransaction(tx, true);
    if (referenceEnabled) setObjectiveReference(paymentReference(tx));
    suggestIntent('Inspect payment ' + tx.reference + '.');
  }

  if (pathname === '/') {
    return (
      <Suspense fallback={<div className="landing" style={{ minHeight: '100vh', background: 'var(--canvas)' }} />}>
        <LandingPage isSignedIn={Boolean(session)} onNavigate={navigate} />
      </Suspense>
    );
  }

  if (pathname === '/login' && !authChecking && !session) {
    return (
      <>
        {authError && (
          <div className="form-error" role="alert" style={{ margin: 16 }}>
            {authError}
          </div>
        )}
        <Suspense fallback={<p className="route-status" role="status">Loading sign-in…</p>}>
          <AuthGate onAuthenticated={() => void restoreSession()} onNavigateHome={() => navigate('/')} />
        </Suspense>
      </>
    );
  }

  if (pathname === '/login' || authChecking || !session) {
    return <p className="route-status" role="status">Checking workspace access…</p>;
  }

  const txList = transactions ?? [];
  const prodList = products ?? [];
  const tkList = tickets ?? [];
  const runList = runs ?? [];
  const compactConsole = activeTab !== 'overview';
  const selectedTicket = activeTab === 'tickets'
    ? tkList.find((ticket) => ticket.id === selectedTicketId) ?? null
    : null;
  const currentPayment = selectedTransaction
    ? txList.find((payment) => payment.id === selectedTransaction.id) ?? selectedTransaction
    : null;
  const availableSelectionCount = prodList.filter((product) => selectedProductIds.includes(product.id)).length;
  const overviewSuggestions = OVERVIEW_SUGGESTIONS.map((suggestion) => {
    if (suggestion.hint === 'Payments' && currentPayment?.status === 'failed') {
      return { ...suggestion, prompt: 'Find why ' + currentPayment.reference + ' failed.' };
    }
    if (session.workspace_id === '00000000-0000-4000-8000-000000000001') {
      if (suggestion.hint === 'Payments') return { ...suggestion, prompt: 'Find why PAY-SYN-1001 failed.' };
      if (suggestion.hint === 'Products') return { ...suggestion, prompt: 'Compare three laptops under INR 80,000.' };
    }
    return suggestion;
  });
  const contextualSuggestions = getContextualSuggestions(
    activeTab, session.role, currentPayment, selectedTicket, availableSelectionCount, Boolean(report), referenceEnabled,
  );

  const isMacPlatform = /mac|iphone|ipad/i.test(navigator.platform || navigator.userAgent);
  const serviceLabel = NAV_ITEMS.find((item) => item.id === activeTab)?.label || activeTab;
  let consoleContextLabel = serviceLabel;
  if (activeTab === 'transactions' && selectedTransaction) {
    consoleContextLabel += ' · ' + selectedTransaction.reference;
    if (detailOpen) consoleContextLabel += ' (detail)';
  }
  if (activeTab === 'products' && selectedProductIds.length > 0) {
    consoleContextLabel += ' · ' + selectedProductIds.length + ' selected';
  }
  if (activeTab === 'reports' && report?.period_label) {
    consoleContextLabel += ' · ' + report.period_label;
  }

  const consoleStateClass =
    intentBusy
      ? 'is-active'
      : lifecycle === 'awaiting_approval'
        ? 'is-approval'
        : lifecycle === 'blocked' || lifecycle === 'failed'
          ? 'is-error'
          : lifecycle === 'verified' || lifecycle === 'already_satisfied'
            ? 'is-verified'
            : '';

  return (
    <div className={`shell ${collapsed ? 'collapsed' : ''}`}>
      <PointerGlow />
      <div className={`scrim ${mobileNav ? 'open' : ''}`} onClick={() => setMobileNav(false)} />

      <aside className={`sidebar ${mobileNav ? 'open' : ''}`}>
        <Logo compact={collapsed} onClick={() => navigateFromUser('/app/overview')} />
        <div className="workspace-id">
          <span className="pill iris">IO</span>
          <span>
            <b>{session.workspace_name}</b>
            <small>{session.role} · synthetic workspace</small>
          </span>
        </div>

        <nav
          className="nav-list"
          aria-label="Main navigation"
          style={{ '--nav-index': NAV_ITEMS.findIndex((item) => item.id === activeTab) } as CSSProperties}
        >
          <span className="nav-indicator" aria-hidden="true" />
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                type="button"
                className={activeTab === item.id ? 'active' : ''}
                aria-current={activeTab === item.id ? 'page' : undefined}
                onClick={() => navigateFromUser(item.path)}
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
            Intent <kbd className="pill">{isMacPlatform ? '⌘K' : 'Ctrl+K'}</kbd>
          </button>

          <div className="account" ref={accountMenuRef}>
            <button type="button" onClick={() => setAccountMenu((a) => !a)} aria-expanded={accountMenu}>
              <b>{session.name}</b>
              <small>
                {session.role} · {session.email}
              </small>
            </button>
            {accountMenu && (
              <div
                className="metric account-menu"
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

        <div className={compactConsole ? 'page' : 'page page-overview'}>
          <div className={compactConsole ? undefined : 'overview-stage'}>
            {!compactConsole && (
              <header className="overview-heading">
                <div>
                  <p>Good day, {session.name.split(' ')[0]}</p>
                  <h1>Intent Studio</h1>
                </div>
                <StudioOrbit lifecycle={lifecycle} />
              </header>
            )}
            <section
              className={`intent-console ${compactConsole ? 'compact' : ''} ${consoleStateClass}`.trim()}
              onBlur={(event) => {
                if (!event.currentTarget.contains(event.relatedTarget)) setConsoleSuggestionsOpen(false);
              }}
            >
              <div className="inspector-head">
                <div className="intent-console-title">
                  {compactConsole && <StudioOrbit lifecycle={lifecycle} />}
                  <span className="eyebrow">Intent Console</span>
                </div>
                <div className="console-context-tools">
                  <span className="console-context-note mono" data-testid="console-context-indicator">
                    View: {consoleContextLabel}
                  </span>
                  <button
                    type="button"
                    className="objective-reference-chip"
                    aria-pressed={referenceEnabled}
                    disabled={intentBusy}
                    title="Use a remembered payment or ticket to interpret follow-up objectives"
                    onClick={() => {
                      if (!referenceEnabled) {
                        if (selectedTicket) setObjectiveReference(ticketReference(selectedTicket));
                        else if (activeTab === 'transactions' && selectedTransaction) {
                          setObjectiveReference(paymentReference(selectedTransaction));
                        }
                      }
                      setReferenceEnabled(!referenceEnabled);
                    }}
                  >
                    {referenceEnabled ? (objectiveReference
                      ? (objectiveReference.kind === 'ticket' ? 'Ticket: ' : 'Payment: ') + objectiveReference.label
                      : 'References on') : 'Use context'}
                  </button>
                  {objectiveReference && (
                    <button type="button" className="objective-reference-clear" disabled={intentBusy}
                      aria-label="Clear objective context" title="Clear objective context"
                      onClick={() => {
                        setObjectiveReference(null);
                        setReferenceEnabled(false);
                      }}
                    >
                      <X size={12} aria-hidden="true" />
                    </button>
                  )}
                </div>
              </div>

              <form
                className="global-intent-form intent-row"
                onSubmit={(e) => {
                  e.preventDefault();
                  void launchIntent(intentQuery);
                }}
              >
                <LayoutGrid size={16} aria-hidden="true" />
                <input
                  ref={intentInputRef}
                  type="text"
                  value={intentQuery}
                  onFocus={() => setConsoleSuggestionsOpen(true)}
                  onChange={(e) => setIntentQuery(e.target.value)}
                  placeholder="What do you want to do?"
                  aria-label="Global intent bar"
                  enterKeyHint="go"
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

              {!compactConsole ? (
                <div className="chips overview-suggestions" role="group" aria-label="Suggested workflows">
                  {overviewSuggestions.map(({ label, prompt, hint, icon: Icon }) => (
                    <button key={hint} type="button" title={prompt} disabled={intentBusy} onClick={() => suggestIntent(prompt)}>
                      <Icon size={16} aria-hidden="true" />
                      <span><small>{hint}</small><strong>{label}</strong></span>
                      <ArrowRight size={14} aria-hidden="true" />
                    </button>
                  ))}
                </div>
              ) : consoleSuggestionsOpen && (
                <div className="chips">
                  {contextualSuggestions.map((prompt) => (
                    <button key={prompt} type="button" disabled={intentBusy} onClick={() => suggestIntent(prompt)}>
                      {prompt}
                    </button>
                  ))}
                </div>
              )}
            </section>
          </div>

          <Inspector
            lifecycle={lifecycle}
            run={activeRun}
            events={activeEvents}
            interpreted={activeInterpreted}
            originContext={runOriginContext}
            clarification={clarification}
            open={inspectorOpen}
            busy={intentBusy}
            currentPayment={currentPayment}
            currentTicket={selectedTicket}
            canWrite={session.role === 'operator' || session.role === 'admin'}
            onToggle={() => setInspectorOpen((o) => !o)}
            onDismiss={() => {
              setActiveRun(null);
              setClarification(null);
              setBannerNotice(null);
              setLifecycle('idle');
            }}
            onRunSuggestedIntent={suggestIntent}
            onApprove={() => void handleApproveRun()}
            onRetry={() => void handleRetryRun()}
            onCancel={() => void handleCancelRun()}
            onOpenActivity={() => navigate('/app/history')}
          />

          <div key={activeTab} className="page-surface">
            {serviceError?.tab === activeTab && (
              <div className="form-error service-error" role="alert">
                <span>{serviceError.message}</span>
                <button type="button" className="btn btn-ghost" onClick={() => {
                  setServiceError(null);
                  if (activeTab === 'tickets' && tickets !== null) {
                    void fetchTicketsPage(ticketPage, ticketFilterStatus, ticketSearch);
                  } else if (activeTab === 'history' && runs !== null) {
                    void fetchRunsPage(activityPage, activityFilters);
                  } else {
                    setReloadService((version) => version + 1);
                  }
                }}>Retry</button>
              </div>
            )}
            {activeTab === 'overview' && (
              <>
                <div className="overview-panel-header overview-metrics-header">
                  <h2>Workspace snapshot</h2>
                  {overview && <span>{overview.period_label}</span>}
                </div>
                <div className="metrics overview-metrics">
                  <div className="metric metric-primary-kpi">
                    <span className="overview-metric-label"><Wallet size={15} aria-hidden="true" />Total transactions</span>
                    <b>{overview ? overview.total_transactions.toLocaleString('en-IN') : <span className="skeleton-value" aria-label="Loading" />}</b>
                  </div>
                  <div className="metric metric-rose">
                    <span className="overview-metric-label"><Activity size={15} aria-hidden="true" />Failed transactions</span>
                    <b>{overview ? overview.failed_transactions.toLocaleString('en-IN') : <span className="skeleton-value" aria-label="Loading" />}</b>
                  </div>
                  <div className={`metric ${overview && overview.failed_without_tickets > 0 ? 'metric-amber' : 'metric-mint'}`}>
                    <span className="overview-metric-label"><FileBarChart size={15} aria-hidden="true" />Failed without tickets</span>
                    <b>{overview ? overview.failed_without_tickets.toLocaleString('en-IN') : <span className="skeleton-value" aria-label="Loading" />}</b>
                  </div>
                  <div className="metric metric-iris">
                    <span className="overview-metric-label"><LifeBuoy size={15} aria-hidden="true" />Open support tickets</span>
                    <b>{overview ? overview.open_tickets.toLocaleString('en-IN') : <span className="skeleton-value" aria-label="Loading" />}</b>
                  </div>
                </div>

                <div className="overview-board">
                  <OverviewPaymentMix overview={overview} />
                  <section className="overview-activity" aria-labelledby="overview-activity-title">
                    <header className="overview-panel-header">
                      <h2 id="overview-activity-title">Recent workflows</h2>
                      <button className="quiet" type="button" onClick={() => navigateFromUser('/app/history')}>
                        View Activity
                      </button>
                    </header>
                    <div className="table">
                      <table>
                        <thead>
                          <tr>
                            <th scope="col">Objective</th>
                            <th scope="col">Status</th>
                          </tr>
                        </thead>
                        <tbody>
                          {runList.length === 0 && (
                            <tr>
                              <td colSpan={2} className="empty">
                                {activityLoading ? 'Loading recent workflows…' : 'No workflows recorded yet. Submit an objective in the intent console above.'}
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
                  </section>
                </div>
              </>
            )}

            {activeTab === 'products' && (
              <ProductsView
                products={prodList}
                loading={products === null && serviceError?.tab !== 'products'}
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
                onSelectTransaction={(payment, openDetail) => {
                  handleSelectTransaction(payment, openDetail);
                  if (referenceEnabled && payment && openDetail) {
                    setObjectiveReference(paymentReference(payment));
                  }
                }}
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
                onSelectTicket={(id) => {
                  setSelectedTicketId(id);
                  const ticket = tkList.find((item) => item.id === id);
                  if (referenceEnabled && ticket) setObjectiveReference(ticketReference(ticket));
                }}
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
                onViewTransactions={(fromIso, toIso) =>
                  navigateToPaymentsWithFilters({
                    status: 'all',
                    search: '',
                    minAmountInr: '',
                    dateFrom: fromIso,
                    dateTo: toIso,
                  })
                }
                onDrillDownFailure={(code, fromIso, toIso) =>
                  navigateToPaymentsWithFilters({
                    status: 'failed',
                    search: code,
                    minAmountInr: '',
                    dateFrom: fromIso,
                    dateTo: toIso,
                  })
                }
              />
            )}

            {activeTab === 'history' && (
              <HistoryView
                runs={runList}
                totalCount={activityTotalCount}
                page={activityPage}
                loading={activityLoading}
                viewerRole={session.role}
                filters={activityFilters}
                members={workspaceMembers}
                onFiltersChange={handleActivityFiltersChange}
                onPageChange={handleActivityPageChange}
              />
            )}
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
              {contextualSuggestions.filter((s) => !intentQuery || s.toLowerCase().includes(intentQuery.toLowerCase())).map(
                (s, i) => (
                  <li key={s}>
                    <button
                      type="button"
                      className={i === 0 ? 'active' : ''}
                      onClick={() => {
                        setPalette(false);
                        suggestIntent(s);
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
