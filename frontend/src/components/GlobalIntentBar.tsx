import { useEffect, useState } from 'react';

import { api } from '../api';
import { dispatchUiActions, type UiDispatchHandlers } from '../uiDispatcher';
import type {
  IntentContext,
  MonthlyReport,
  NavTab,
  Product,
  RunEvent,
  RunRecord,
  Transaction,
  UiActionCommand,
} from '../types';

interface GlobalIntentBarProps {
  currentService: NavTab;
  currentRoute: string;
  selectedTransaction: Transaction | null;
  detailOpen: boolean;
  transactionsLoaded: boolean;
  selectedProductIds: string[];
  reportDateFrom: string;
  reportDateTo: string;
  activeFilters?: Record<string, unknown>;
  lastCreatedTicketIds?: string[];
  dispatchHandlers: UiDispatchHandlers;
  onWorkflowStarted: (runId: string | null, status: string, error?: string | null) => void;
  onHandoffToStudio: (run: RunRecord, events: RunEvent[]) => void;
}

export function GlobalIntentBar({
  currentService,
  currentRoute,
  selectedTransaction,
  detailOpen,
  transactionsLoaded,
  selectedProductIds,
  reportDateFrom,
  reportDateTo,
  activeFilters,
  lastCreatedTicketIds,
  dispatchHandlers,
  onWorkflowStarted,
  onHandoffToStudio,
}: GlobalIntentBarProps) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ kind: 'info' | 'gate' | 'danger'; message: string } | null>(null);

  useEffect(() => {
    if (!busy) {
      setNotice(null);
    }
  }, [currentRoute]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = text.trim();
    if (!trimmed || busy) return;

    setBusy(true);
    setNotice(null);
    onWorkflowStarted(null, 'running', null);

    const ctx: IntentContext = {
      current_view: detailOpen && selectedTransaction ? 'transaction_detail' : currentService,
      transaction_id: selectedTransaction?.id ?? null,
      transaction_reference: selectedTransaction?.reference ?? null,
      loaded_transactions: transactionsLoaded,
      context_loaded_at: new Date().toISOString(),
      product_ids: selectedProductIds,
      report_date_from: reportDateFrom || undefined,
      report_date_to: reportDateTo || undefined,
      active_filters: activeFilters,
      last_created_ticket_ids: lastCreatedTicketIds,
    };

    try {
      const interpreted = await api.interpretIntent(undefined, trimmed, ctx);

      if (interpreted.clarification_needed) {
        if (interpreted.clarification_type === 'select_products') {
          dispatchHandlers.navigate('/app/products');
          setNotice({
            kind: 'gate',
            message: interpreted.clarification_question || 'Select 3 products in Products to compare.',
          });
        } else {
          setNotice({
            kind: 'gate',
            message: interpreted.clarification_question || 'Please provide additional details.',
          });
        }
        onWorkflowStarted(null, 'clarification_required', null);
        return;
      }

      if (interpreted.objective === 'unsupported') {
        setNotice({
          kind: 'danger',
          message: interpreted.unsupported_reason || 'This request is outside the supported workspace actions.',
        });
        onWorkflowStarted(null, 'blocked', null);
        return;
      }

      const planned = await api.planRun(undefined, interpreted, ctx, true, false);
      const { run, events } = planned;

      if (run.status === 'blocked') {
        setNotice({
          kind: 'danger',
          message: run.plan.reason || 'You do not have permission for this workflow.',
        });
        onWorkflowStarted(run.id, run.status, run.plan.reason);
        return;
      }

      if (run.plan.requires_approval && run.status === 'planned') {
        onHandoffToStudio(run, events);
        dispatchHandlers.navigate('/app/intent');
        setNotice({
          kind: 'gate',
          message: `Approval required for ${run.plan.proposed_targets?.length || 0} record(s). Review scope below.`,
        });
        onWorkflowStarted(run.id, run.status, null);
        return;
      }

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
      const report = (run.result?.report || null) as MonthlyReport | null;

      if (uiActions.length > 0) {
        const outcome = dispatchUiActions(
          uiActions,
          { fetchedTx: mergedTx, comparedProducts: comparison?.products, report },
          currentRoute,
          selectedTransaction?.id ?? null,
          detailOpen,
          dispatchHandlers,
        );
        const exportAction = uiActions.find((a) => a.type === 'OPEN_REPORT' && Boolean(a.params?.export_csv));
        if (exportAction && report) {
          void api.downloadMonthlyCsv({ from: report.date_from, to: report.date_to });
        }
        if (outcome.confirmedActions.length > 0) {
          await api.acknowledgeUiActions(run.id, {
            confirmed_actions: outcome.confirmedActions,
            route: outcome.finalRoute,
            selected_transaction_id: outcome.selectedTransactionId,
            detail_open: outcome.detailOpen,
          });
        }
        setNotice({
          kind: 'info',
          message: `Completed in ${run.plan.steps.length} step${run.plan.steps.length === 1 ? '' : 's'}.`,
        });
      } else if (run.plan.status === 'no_op_satisfied') {
        setNotice({
          kind: 'info',
          message: String(run.result?.message || run.plan.reason || 'Goal already satisfied.'),
        });
      } else if (interpreted.objective === 'investigate_payment' && mergedTx) {
        dispatchHandlers.setSelectedTransaction(mergedTx, true);
        setNotice({
          kind: 'info',
          message: `${mergedTx.reference} is already open in Payments (0 extra steps needed).`,
        });
      }

      onWorkflowStarted(run.id, run.status, null);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to execute intent.';
      setNotice({ kind: 'danger', message: msg });
      onWorkflowStarted(null, 'failed', msg);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="global-intent-wrap">
      <form onSubmit={handleSubmit} className="global-intent-form">
        <input
          type="text"
          className="input"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder='Ask IntentOS from anywhere (e.g. "Find why PAY-SYN-1001 failed." or "Compare three laptops under ₹80,000.")'
          aria-label="Global intent bar"
          disabled={busy}
        />
        <button type="submit" className="btn-primary" disabled={busy || !text.trim()}>
          {busy ? 'Running…' : 'Go'}
        </button>
      </form>
      {notice && (
        <div className={`alert-banner ${notice.kind}`} role="status" style={{ marginTop: 8 }}>
          {notice.message}
        </div>
      )}
    </div>
  );
}
