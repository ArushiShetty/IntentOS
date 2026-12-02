export type Role = 'admin' | 'operator' | 'viewer';

export type NavTab = 'overview' | 'intent' | 'transactions' | 'tickets' | 'history';

export interface DemoUser {
  id: string;
  email: string;
  name: string;
  workspace_id: string;
  workspace_name: string;
  role: Role;
}

export interface SessionUser {
  user_id: string;
  email: string;
  name: string;
  workspace_id: string;
  workspace_name: string;
  role: Role;
  auth_mode: string;
}

export interface Transaction {
  id: string;
  workspace_id: string;
  reference: string;
  customer_label: string;
  amount_minor: number;
  currency: string;
  status: 'failed' | 'succeeded' | 'pending';
  failure_code: string | null;
  failure_detail: string | null;
  created_at: string;
  ticket_id: string | null;
  ticket_status: string | null;
  ticket_summary?: string | null;
}

export interface Ticket {
  id: string;
  workspace_id: string;
  transaction_id: string;
  summary: string;
  status: 'open' | 'resolved';
  created_by: string;
  created_by_name?: string;
  created_at: string;
  transaction_reference?: string;
  customer_label?: string;
  amount_minor?: number;
  currency?: string;
  failure_code?: string | null;
}

export interface IntentContext {
  current_view: string;
  transaction_id?: string | null;
  transaction_reference?: string | null;
  loaded_transactions?: boolean;
}

export interface StructuredIntent {
  raw_text: string;
  objective:
    | 'investigate_payment'
    | 'triage_failed_payments'
    | 'monthly_report'
    | 'compare_products'
    | 'unsupported';
  target_entities: string[];
  transaction_id: string | null;
  transaction_reference: string | null;
  filters: Record<string, unknown>;
  time_range_days: number | null;
  write_intent: boolean;
  required_outputs: string[];
  clarification_needed: boolean;
  clarification_question: string | null;
  unsupported_reason: string | null;
  planned_placeholder: boolean;
  parser_source: 'gemini' | 'deterministic_fallback';
  model_id?: string | null;
}

export interface PlanStep {
  name: string;
  label: string;
  cost: number;
  roles: Role[];
  requires: string[];
  adds: string[];
  requires_approval: boolean;
  verification: string;
}

export interface WorkflowPlan {
  status: 'planned' | 'blocked_permission' | 'unsupported' | 'clarification_required' | 'no_path';
  reason: string | null;
  initial_facts: string[];
  goal_facts: string[];
  steps: PlanStep[];
  total_cost: number;
  requires_approval: boolean;
  target_transaction_ids: string[];
}

export interface RunRecord {
  id: string;
  workspace_id: string;
  actor_id: string;
  actor_name?: string;
  actor_email?: string;
  intent: StructuredIntent;
  plan: WorkflowPlan;
  plan_hash: string;
  status: 'planned' | 'approved' | 'running' | 'completed' | 'failed' | 'blocked' | 'cancelled';
  approved_by: string | null;
  approved_at: string | null;
  expires_at: string | null;
  result: Record<string, unknown>;
  created_at: string;
}

export interface RunEvent {
  id: number;
  run_id: string;
  action: string;
  status: string;
  detail: Record<string, unknown>;
  created_at: string;
}
