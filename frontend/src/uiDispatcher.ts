import type {
  ActivityFilters,
  MonthlyReport,
  Product,
  ProductFilters,
  Transaction,
  TransactionFilters,
  UiActionCommand,
  UiActionType,
} from './types';

const ALLOWLISTED_ACTIONS = new Set<UiActionType>([
  'NAVIGATE_TO_SERVICE',
  'SET_TRANSACTION_FILTERS',
  'SELECT_TRANSACTION',
  'OPEN_TRANSACTION_DETAIL',
  'SET_PRODUCT_FILTERS',
  'SELECT_PRODUCTS',
  'OPEN_COMPARISON',
  'SET_REPORT_DATE_RANGE',
  'OPEN_REPORT',
  'OPEN_SUPPORT',
  'SELECT_TICKETS',
  'OPEN_ACTIVITY',
  'SET_ACTIVITY_FILTERS',
]);

const ALLOWED_SERVICES: Record<string, string> = {
  transactions: '/app/transactions',
  payments: '/app/transactions',
  products: '/app/products',
  tickets: '/app/tickets',
  support: '/app/tickets',
  reports: '/app/reports',
  intent: '/app/intent',
  history: '/app/history',
  overview: '/app/overview',
};

export interface UiDispatchContextData {
  fetchedTx?: Transaction | null;
  comparedProducts?: Product[];
  report?: MonthlyReport | null;
}

export interface UiDispatchHandlers {
  navigate: (path: string) => void;
  setSelectedTransaction: (tx: Transaction | null, openDetail: boolean) => void;
  setTransactionFilters: (next: TransactionFilters) => void;
  setProductFilters: (next: Partial<ProductFilters>) => void;
  setSelectedProductIds: (ids: string[], openComparison: boolean) => void;
  setReportState: (report: MonthlyReport | null, from?: string, to?: string) => void;
  setTicketFilterStatus: (
    status: 'all' | 'open' | 'resolved',
    highlightIds: string[],
    selectedTicketId?: string | null,
    search?: string,
  ) => void;
  setActivityFilters?: (next: Partial<ActivityFilters>) => void;
}

export interface UiDispatchOutcome {
  confirmedActions: UiActionType[];
  finalRoute: string;
  selectedTransactionId: string | null;
  detailOpen: boolean;
}

/**
 * Universal allowlisted frontend UI action dispatcher across all 4 IntentOS services.
 */
export function dispatchUiActions(
  commands: UiActionCommand[],
  data: UiDispatchContextData,
  currentRoute: string,
  currentSelectedTxId: string | null,
  currentDetailOpen: boolean,
  handlers: UiDispatchHandlers,
): UiDispatchOutcome {
  const confirmedActions: UiActionType[] = [];
  let finalRoute = currentRoute;
  let selectedId = currentSelectedTxId;
  let detailOpen = currentDetailOpen;
  let ticketStatusState: 'all' | 'open' | 'resolved' = 'all';
  let ticketSearchState: string | undefined = undefined;

  for (const cmd of commands) {
    if (!ALLOWLISTED_ACTIONS.has(cmd.type)) continue;
    const p = cmd.params || {};

    switch (cmd.type) {
      case 'NAVIGATE_TO_SERVICE': {
        const svc = typeof p.service === 'string' ? p.service : '';
        const targetPath = ALLOWED_SERVICES[svc];
        if (targetPath) {
          if (finalRoute !== targetPath) handlers.navigate(targetPath);
          finalRoute = targetPath;
          confirmedActions.push('NAVIGATE_TO_SERVICE');
        }
        break;
      }
      case 'SET_TRANSACTION_FILTERS': {
        const status = (p.status as TransactionFilters['status']) || 'all';
        const search = typeof p.search === 'string' ? p.search : '';
        const minAmountInr =
          typeof p.min_amount_minor === 'number' ? String(Math.round(p.min_amount_minor / 100)) : '';
        const dateFrom = typeof p.date_from === 'string' ? p.date_from : '';
        const dateTo = typeof p.date_to === 'string' ? p.date_to : '';
        handlers.setTransactionFilters({ status, search, minAmountInr, dateFrom, dateTo });
        confirmedActions.push('SET_TRANSACTION_FILTERS');
        break;
      }
      case 'SELECT_TRANSACTION': {
        const txId = (typeof p.transaction_id === 'string' ? p.transaction_id : null) || data.fetchedTx?.id || null;
        if (txId && data.fetchedTx && data.fetchedTx.id === txId) {
          if (!confirmedActions.includes('SET_TRANSACTION_FILTERS')) {
            handlers.setTransactionFilters({ status: 'all', search: data.fetchedTx.reference });
          }
          handlers.setSelectedTransaction(data.fetchedTx, detailOpen);
          selectedId = txId;
          confirmedActions.push('SELECT_TRANSACTION');
        }
        break;
      }
      case 'OPEN_TRANSACTION_DETAIL': {
        const txId = (typeof p.transaction_id === 'string' ? p.transaction_id : null) || data.fetchedTx?.id || selectedId;
        if (txId && data.fetchedTx && data.fetchedTx.id === txId) {
          if (!confirmedActions.includes('SET_TRANSACTION_FILTERS')) {
            handlers.setTransactionFilters({ status: 'all', search: data.fetchedTx.reference });
          }
          detailOpen = true;
          selectedId = txId;
          handlers.setSelectedTransaction(data.fetchedTx, true);
          confirmedActions.push('OPEN_TRANSACTION_DETAIL');
        }
        break;
      }
      case 'SET_PRODUCT_FILTERS': {
        handlers.setProductFilters({
          search: '',
          category: typeof p.category === 'string' ? p.category : 'all',
          maxPriceInr: typeof p.max_price_minor === 'number' ? String(Math.round(p.max_price_minor / 100)) : '',
          sortBy: (p.sort_by as ProductFilters['sortBy']) || 'price_asc',
        });
        confirmedActions.push('SET_PRODUCT_FILTERS');
        break;
      }
      case 'SELECT_PRODUCTS': {
        const ids = Array.isArray(p.product_ids) ? (p.product_ids as string[]) : [];
        handlers.setSelectedProductIds(ids, false);
        confirmedActions.push('SELECT_PRODUCTS');
        break;
      }
      case 'OPEN_COMPARISON': {
        const ids = Array.isArray(p.product_ids) ? (p.product_ids as string[]) : [];
        handlers.setSelectedProductIds(ids, true);
        confirmedActions.push('OPEN_COMPARISON');
        break;
      }
      case 'SET_REPORT_DATE_RANGE': {
        handlers.setReportState(
          data.report ?? null,
          typeof p.date_from === 'string' ? p.date_from : undefined,
          typeof p.date_to === 'string' ? p.date_to : undefined,
        );
        confirmedActions.push('SET_REPORT_DATE_RANGE');
        break;
      }
      case 'OPEN_REPORT': {
        handlers.setReportState(
          data.report ?? null,
          typeof p.date_from === 'string' ? p.date_from : undefined,
          typeof p.date_to === 'string' ? p.date_to : undefined,
        );
        confirmedActions.push('OPEN_REPORT');
        break;
      }
      case 'OPEN_SUPPORT': {
        ticketStatusState =
          p.status === 'open' || p.status === 'resolved' || p.status === 'all' ? p.status : 'all';
        ticketSearchState = typeof p.search === 'string' ? p.search : '';
        handlers.setTicketFilterStatus(ticketStatusState, [], null, ticketSearchState);
        confirmedActions.push('OPEN_SUPPORT');
        break;
      }
      case 'SELECT_TICKETS': {
        const ids = Array.isArray(p.ticket_ids) ? (p.ticket_ids as string[]) : [];
        const selTicketId = typeof p.selected_ticket_id === 'string' ? p.selected_ticket_id : null;
        handlers.setTicketFilterStatus(ticketStatusState, ids, selTicketId, ticketSearchState);
        confirmedActions.push('SELECT_TICKETS');
        break;
      }
      case 'OPEN_ACTIVITY': {
        const scope = p.scope === 'workspace' ? 'workspace' : 'self';
        handlers.setActivityFilters?.({ scope });
        confirmedActions.push('OPEN_ACTIVITY');
        break;
      }
      case 'SET_ACTIVITY_FILTERS': {
        handlers.setActivityFilters?.({
          scope: p.scope === 'workspace' ? 'workspace' : 'self',
          status: typeof p.status === 'string' ? p.status : 'all',
          source: p.source === 'manual' || p.source === 'intent' ? p.source : 'all',
          actorId: typeof p.actor_id === 'string' ? p.actor_id : '',
          dateFrom: typeof p.date_from === 'string' ? p.date_from.slice(0, 10) : '',
          dateTo: typeof p.date_to === 'string' ? p.date_to.slice(0, 10) : '',
        });
        confirmedActions.push('SET_ACTIVITY_FILTERS');
        break;
      }
    }
  }

  return {
    confirmedActions,
    finalRoute,
    selectedTransactionId: selectedId,
    detailOpen,
  };
}
