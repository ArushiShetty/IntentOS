import type { RunRecord } from '../types';

export function runTone(status: string): 'mint' | 'rose' | 'amber' | 'iris' | 'slate' {
  if (status === 'completed' || status === 'no_op_satisfied' || status === 'verified') return 'mint';
  if (status === 'failed' || status === 'blocked' || status === 'blocked_permission' || status === 'cancelled') return 'rose';
  if (status === 'planned' || status === 'clarification_required' || status === 'awaiting_approval') return 'amber';
  if (status === 'running' || status === 'approved') return 'iris';
  return 'slate';
}

export function runLabel(run: Pick<RunRecord, 'status' | 'plan' | 'intent'>): string {
  if (run.plan?.status === 'no_op_satisfied' && run.status === 'completed') {
    if (run.intent?.objective === 'open_linked_ticket') {
      return 'No linked ticket';
    }
    return 'Already satisfied';
  }
  const map: Record<string, string> = {
    planned: run.plan?.requires_approval ? 'Awaiting approval' : 'Planned',
    approved: 'Approved',
    running: 'Executing',
    completed: 'Verified & complete',
    failed: 'Needs attention',
    blocked: 'Permission denied',
    cancelled: 'Cancelled',
  };
  return map[run.status] || run.status;
}

export function objectiveTitle(objective: string): string {
  const titles: Record<string, string> = {
    investigate_payment: 'Investigate payment',
    filter_payments: 'Filter payments',
    triage_failed_payments: 'Triage failed payments',
    open_linked_ticket: 'Linked support ticket',
    list_tickets: 'Support tickets',
    resolve_ticket: 'Resolve support ticket',
    monthly_report: 'Monthly operations report',
    compare_products: 'Compare products',
    query_activity: 'Activity audit',
    manual_create_ticket: 'Manual ticket created',
    manual_update_ticket: 'Manual ticket updated',
    unsupported: 'Unsupported request',
  };
  return titles[objective] || objective.replace(/_/g, ' ');
}

export function eventTone(status: string): 'mint' | 'rose' | 'amber' | 'iris' | 'slate' {
  if (status === 'server_verified' || status === 'ui_confirmed' || status === 'completed') return 'mint';
  if (status === 'failed' || status === 'blocked') return 'rose';
  if (status === 'approved' || status === 'planned') return 'amber';
  if (status === 'dispatched_to_client' || status === 'running') return 'iris';
  return 'slate';
}

export function eventStatusLabel(status: string): string {
  const map: Record<string, string> = {
    planned: 'Planned',
    approved: 'Approved',
    server_verified: 'Server verified',
    dispatched_to_client: 'Dispatched to UI',
    ui_confirmed: 'UI confirmed',
    failed: 'Failed',
    blocked: 'Blocked',
  };
  return map[status] || status;
}

const FAILURE_LABELS: Record<string, string> = {
  gateway_timeout: 'Gateway timeout',
  insufficient_funds: 'Insufficient funds',
  suspected_fraud: 'Suspected fraud',
  expired_card: 'Expired card',
  duplicate_attempt: 'Duplicate attempt',
};

export function humanFailureReason(code?: string | null): string {
  if (!code) return '—';
  return FAILURE_LABELS[code] || code.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase());
}
