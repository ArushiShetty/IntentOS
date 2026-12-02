import { useState } from 'react';

import { api } from '../api';
import { dispatchUiActions } from '../uiDispatcher';
import type { IntentContext, NavTab, RunEvent, RunRecord, Transaction, UiActionCommand } from '../types';

interface GlobalIntentBarProps {
  currentService: NavTab;
  currentRoute: string;
  selectedTransaction: Transaction | null;
  detailOpen: boolean;
  transactionsLoaded: boolean;
  selectedProductIds: string[];
  onNavigate: (path: string) => void;
  onSelectTransaction: (tx: Transaction | null, openDetail: boolean) => void;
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
  onNavigate,
  onSelectTransaction,
  onWorkflowStarted,
  onHandoffToStudio,
}: GlobalIntentBarProps) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ kind: 'info' | 'gate' | 'danger'; message: string } | null>(null);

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
      product_ids: selectedProductIds,
    };

    try {
      const interpreted = await api.interpretIntent(undefined, trimmed, ctx);

      if (interpreted.clarification_needed && interpreted.clarification_type !== 'select_products') {
        setNotice({
          kind: 'gate',
          message: interpreted.clarification_question || 'Please specify a valid payment reference.',
        });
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

      const uiActions = (run.result?.ui_actions || []) as UiActionCommand[];
      const fetchedTx = (run.result?.transaction || null) as Transaction | null;
      const relatedTicket = run.result?.related_ticket as Record<string, unknown> | null | undefined;

      if (interpreted.objective === 'investigate_payment' && fetchedTx) {
        const mergedTx: Transaction = {
          ...fetchedTx,
          ticket_id: (relatedTicket?.id as string | undefined) ?? fetchedTx.ticket_id ?? null,
          ticket_status: (relatedTicket?.status as string | undefined) ?? fetchedTx.ticket_status ?? null,
          ticket_summary: (relatedTicket?.summary as string | undefined) ?? fetchedTx.ticket_summary ?? null,
        };

        if (uiActions.length > 0) {
          const outcome = dispatchUiActions(
            uiActions,
            mergedTx,
            currentRoute,
            selectedTransaction?.id ?? null,
            detailOpen,
            {
              navigate: onNavigate,
              setSelectedTransaction: onSelectTransaction,
            },
          );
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
            message: `Opened ${mergedTx.reference} in Payments (${run.plan.steps.length} step${run.plan.steps.length === 1 ? '' : 's'}).`,
          });
        } else {
          onSelectTransaction(mergedTx, true);
          setNotice({
            kind: 'info',
            message: `${mergedTx.reference} is already open in Payments (0 extra steps needed).`,
          });
        }
        onWorkflowStarted(run.id, run.status, null);
        return;
      }

      // Non-navigation workflows (triage, report, product comparison) hand off to Intent Studio
      onHandoffToStudio(run, events);
      onNavigate('/app/intent');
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
          placeholder='Ask IntentOS from anywhere (e.g. "Find why PAY-SYN-1001 failed.")'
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
