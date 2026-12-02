import type { Transaction, UiActionCommand, UiActionType } from './types';

const ALLOWLISTED_ACTIONS = new Set<UiActionType>([
  'NAVIGATE_TO_SERVICE',
  'SELECT_TRANSACTION',
  'OPEN_TRANSACTION_DETAIL',
]);

const ALLOWED_SERVICES: Record<string, string> = {
  transactions: '/app/transactions',
  payments: '/app/transactions',
  intent: '/app/intent',
  tickets: '/app/tickets',
  history: '/app/history',
  overview: '/app/overview',
};

export interface UiDispatchHandlers {
  navigate: (path: string) => void;
  setSelectedTransaction: (tx: Transaction | null, openDetail: boolean) => void;
}

export interface UiDispatchOutcome {
  confirmedActions: UiActionType[];
  finalRoute: string;
  selectedTransactionId: string | null;
  detailOpen: boolean;
}

/**
 * Allowlisted frontend UI action dispatcher.
 * Rejects any unallowlisted action or route and mutates only typed React state + router.
 */
export function dispatchUiActions(
  commands: UiActionCommand[],
  fetchedTx: Transaction | null,
  currentRoute: string,
  currentSelectedTxId: string | null,
  currentDetailOpen: boolean,
  handlers: UiDispatchHandlers,
): UiDispatchOutcome {
  const confirmedActions: UiActionType[] = [];
  let finalRoute = currentRoute;
  let selectedId = currentSelectedTxId;
  let detailOpen = currentDetailOpen;

  for (const cmd of commands) {
    if (!ALLOWLISTED_ACTIONS.has(cmd.type)) {
      continue;
    }

    if (cmd.type === 'NAVIGATE_TO_SERVICE') {
      const targetPath = cmd.params.service ? ALLOWED_SERVICES[cmd.params.service] : undefined;
      if (targetPath) {
        handlers.navigate(targetPath);
        finalRoute = targetPath;
        confirmedActions.push('NAVIGATE_TO_SERVICE');
      }
    } else if (cmd.type === 'SELECT_TRANSACTION') {
      const txId = cmd.params.transaction_id || fetchedTx?.id || null;
      if (txId && fetchedTx && fetchedTx.id === txId) {
        handlers.setSelectedTransaction(fetchedTx, detailOpen);
        selectedId = txId;
        confirmedActions.push('SELECT_TRANSACTION');
      }
    } else if (cmd.type === 'OPEN_TRANSACTION_DETAIL') {
      const txId = cmd.params.transaction_id || fetchedTx?.id || selectedId;
      if (txId && fetchedTx && fetchedTx.id === txId) {
        detailOpen = true;
        selectedId = txId;
        handlers.setSelectedTransaction(fetchedTx, true);
        confirmedActions.push('OPEN_TRANSACTION_DETAIL');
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
