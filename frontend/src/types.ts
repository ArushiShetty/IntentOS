export type Role = 'admin' | 'operator' | 'viewer';

export type NavTab = 'overview' | 'intent' | 'products' | 'transactions' | 'tickets' | 'reports' | 'history';

export interface WorkspaceMember {
  user_id: string;
  email: string;
  name: string;
  role: Role;
}

export interface ActivityFilters {
  scope: 'self' | 'workspace';
  status: string;
  source: 'all' | 'intent' | 'manual';
  actorId: string;
  search: string;
  dateFrom: string;
  dateTo: string;
}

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

export interface OverviewMetrics {
  workspace_id: string;
  period_label: string;
  total_transactions: number;
  failed_transactions: number;
  succeeded_transactions: number;
  succeeded_rate_pct: number;
  failed_without_tickets: number;
  open_tickets: number;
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

export interface Product {
  id: string;
  workspace_id: string;
  sku: string;
  name: string;
  category: string;
  monthly_price_minor: number;
  currency: string;
  availability: 'in_stock' | 'limited' | 'preorder';
  stock_quantity: number;
  description: string;
  specs: Record<string, unknown>;
  settlement_sla_hours: number;
  transaction_fee_bps: number;
  supported_rails: string;
  fraud_shield_included: boolean;
}

export interface MonthlyReport {
  date_from: string;
  date_to: string;
  period_label: string;
  total_transactions: number;
  total_amount_minor: number;
  succeeded_amount_minor: number;
  failed_amount_minor: number;
  currency: string;
  status_breakdown: Record<string, number>;
  failure_codes: Record<string, number>;
  csv_path?: string;
}

export interface ProductFilters {
  category: string;
  maxPriceInr: string;
  sortBy: 'price_asc' | 'price_desc' | 'name';
  search: string;
}

export interface ObjectiveReference {
  kind: 'payment' | 'ticket';
  record_id: string;
  observed_at: string;
}

export interface IntentContext {
  current_view: string;
  transaction_id?: string | null;
  transaction_reference?: string | null;
  loaded_transactions?: boolean;
  context_loaded_at?: string;
  product_ids?: string[];
  report_date_from?: string;
  report_date_to?: string;
  active_filters?: Record<string, unknown>;
  last_created_ticket_ids?: string[];
  selected_ticket_id?: string | null;
  use_objective_reference?: boolean;
  objective_reference?: ObjectiveReference | null;
}

export interface StructuredIntent {
  raw_text: string;
  objective:
    | 'investigate_payment'
    | 'filter_payments'
    | 'triage_failed_payments'
    | 'open_linked_ticket'
    | 'list_tickets'
    | 'resolve_ticket'
    | 'monthly_report'
    | 'compare_products'
    | 'query_activity'
    | 'unsupported';
  target_service?: string;
  target_entities: string[];
  transaction_id: string | null;
  transaction_reference: string | null;
  product_ids: string[];
  filters: Record<string, unknown>;
  time_range_days: number | null;
  write_intent: boolean;
  required_outputs: string[];
  clarification_needed: boolean;
  clarification_type?: 'transaction' | 'select_products' | 'general' | null;
  clarification_question: string | null;
  unsupported_reason: string | null;
  planned_placeholder: boolean;
  parser_source: 'deterministic_fast_path' | 'gemini' | 'deterministic_fallback';
  model_id?: string | null;
}

export type ActionCategory = 'ui' | 'data' | 'business';

export type UiActionType =
  | 'NAVIGATE_TO_SERVICE'
  | 'SET_TRANSACTION_FILTERS'
  | 'SELECT_TRANSACTION'
  | 'OPEN_TRANSACTION_DETAIL'
  | 'SET_PRODUCT_FILTERS'
  | 'SELECT_PRODUCTS'
  | 'OPEN_COMPARISON'
  | 'SET_REPORT_DATE_RANGE'
  | 'OPEN_REPORT'
  | 'OPEN_SUPPORT'
  | 'SELECT_TICKETS'
  | 'OPEN_ACTIVITY'
  | 'SET_ACTIVITY_FILTERS';

export interface UiActionCommand {
  type: UiActionType;
  params: Record<string, unknown>;
}

export interface TransactionFilters {
  status: 'all' | 'failed' | 'succeeded' | 'pending';
  search: string;
  minAmountInr?: string;
  dateFrom?: string;
  dateTo?: string;
}

export interface PlanStep {
  name: string;
  label: string;
  action_type?: ActionCategory;
  cost: number;
  roles: Role[];
  requires: string[];
  adds: string[];
  requires_approval: boolean;
  verification: string;
}

export interface ProposedTarget {
  id: string;
  reference: string;
  customer_label: string;
  amount_minor: number;
  currency: string;
  failure_code: string | null;
}

export interface WorkflowPlan {
  status: 'planned' | 'blocked_permission' | 'unsupported' | 'clarification_required' | 'no_path' | 'no_op_satisfied';
  reason: string | null;
  initial_facts: string[];
  goal_facts: string[];
  steps: PlanStep[];
  total_cost: number;
  explored_states?: number;
  available_actions_count?: number;
  eliminated_steps?: { action: string; reason: string }[];
  permission_decision?: { role: string; allowed: boolean; write_intent: boolean; reason: string };
  requires_approval: boolean;
  target_transaction_ids: string[];
  proposed_targets?: ProposedTarget[];
  target_ticket?: { id: string; transaction_reference: string | null; status: string };
  optimization?: {
    baseline_step_count: number;
    baseline_cost: number;
    reused_facts: string[];
    skipped_actions: string[];
  };
  excluded_summary?: {
    total_failed_in_range?: number;
    already_have_ticket?: number;
    eligible_without_ticket?: number;
  };
}

export interface RunRecord {
  id: string;
  workspace_id: string;
  actor_id: string;
  actor_name?: string;
  actor_email?: string;
  actor_role?: Role | string;
  intent: StructuredIntent;
  plan: WorkflowPlan;
  plan_hash?: string;
  status: 'planned' | 'approved' | 'running' | 'completed' | 'failed' | 'blocked' | 'cancelled';
  approved_by?: string | null;
  approved_at?: string | null;
  expires_at?: string | null;
  result?: Record<string, unknown>;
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
