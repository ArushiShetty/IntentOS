import { getValidAccessToken } from './authSession';
import type {
  DemoUser,
  IntentContext,
  Product,
  RunEvent,
  RunRecord,
  SessionUser,
  StructuredIntent,
  Ticket,
  Transaction,
} from './types';

export const API_BASE_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '');

const inflightGets = new Map<string, Promise<unknown>>();

async function request<T>(path: string, token?: string | null, init?: RequestInit): Promise<T> {
  const method = (init?.method || 'GET').toUpperCase();
  const dedupeKey = method === 'GET' ? `${method}:${path}:${token || ''}` : null;
  if (dedupeKey && inflightGets.has(dedupeKey)) {
    return inflightGets.get(dedupeKey) as Promise<T>;
  }

  const runFetch = async (): Promise<T> => {
    const resolvedToken = token ?? (await getValidAccessToken());
    const headers = new Headers(init?.headers);
    headers.set('Accept', 'application/json');
    if (init?.body && !headers.has('Content-Type')) {
      headers.set('Content-Type', 'application/json');
    }
    if (resolvedToken) {
      headers.set('Authorization', `Bearer ${resolvedToken}`);
    }
    let resp: Response;
    try {
      resp = await fetch(`${API_BASE_URL}${path}`, { ...init, headers });
    } catch {
      throw new Error('Network error: unable to reach the application server.');
    }
    if (!resp.ok) {
      let message = `Request failed (${resp.status})`;
      try {
        const errBody = (await resp.json()) as { detail?: string };
        if (errBody.detail) message = errBody.detail;
      } catch {
        // ignore json parse failure
      }
      throw new Error(message);
    }
    return (await resp.json()) as T;
  };

  if (dedupeKey) {
    const promise = runFetch().finally(() => {
      inflightGets.delete(dedupeKey);
    });
    inflightGets.set(dedupeKey, promise);
    return promise;
  }

  return runFetch();
}

export const api = {
  getHealth: () =>
    request<{
      status: string;
      phase: string;
      execution_enabled: boolean;
      auth_mode: string;
      database_backend: string;
      production_mode: boolean;
    }>('/health'),

  getDemoUsers: () => request<{ dev_auth_enabled: boolean; users: DemoUser[] }>('/auth/demo-users'),

  devLogin: (user_id: string, workspace_id?: string) =>
    request<{ access_token: string; user: DemoUser }>('/auth/dev-login', null, {
      method: 'POST',
      body: JSON.stringify({ user_id, workspace_id }),
    }),

  getMe: (token?: string) => request<SessionUser>('/auth/me', token),

  listTransactions: (
    token?: string,
    params?: { status?: string; search?: string; limit?: number; offset?: number },
  ) => {
    const qs = new URLSearchParams();
    if (params?.status && params.status !== 'all') qs.set('status', params.status);
    if (params?.search) qs.set('search', params.search);
    if (params?.limit) qs.set('limit', String(params.limit));
    if (params?.offset) qs.set('offset', String(params.offset));
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return request<{ workspace_id: string; items: Transaction[] }>(`/transactions${suffix}`, token);
  },

  listTickets: (token?: string, limit = 50) =>
    request<{ workspace_id: string; items: Ticket[] }>(`/tickets?limit=${limit}`, token),

  createTicket: (token: string | undefined, transaction_id: string, summary: string) =>
    request<{ ticket: Ticket; verified: boolean }>('/tickets', token, {
      method: 'POST',
      body: JSON.stringify({ transaction_id, summary }),
    }),

  listProducts: (token?: string) =>
    request<{ workspace_id: string; items: Product[] }>('/products', token),

  interpretIntent: (token: string | undefined, text: string, context: IntentContext) =>
    request<StructuredIntent>('/intents/interpret', token, {
      method: 'POST',
      body: JSON.stringify({ text, context }),
    }),

  planRun: (
    token: string | undefined,
    intent: StructuredIntent,
    context: IntentContext,
    autoExecuteReadonly = true,
    simulateTransientFailure = false,
  ) =>
    request<{ run: RunRecord; events: RunEvent[] }>('/runs/plan', token, {
      method: 'POST',
      body: JSON.stringify({
        intent,
        context,
        auto_execute_readonly: autoExecuteReadonly,
        simulate_transient_failure: simulateTransientFailure,
      }),
    }),

  approveAndExecuteRun: (
    token: string | undefined,
    runId: string,
    simulateTransientFailure = false,
  ) =>
    request<{ run: RunRecord; events: RunEvent[] }>(`/runs/${runId}/approve-and-execute`, token, {
      method: 'POST',
      body: JSON.stringify({ simulate_transient_failure: simulateTransientFailure }),
    }),

  executeRun: (token: string | undefined, runId: string, simulateTransientFailure = false) =>
    request<{ run: RunRecord; events: RunEvent[] }>(`/runs/${runId}/execute`, token, {
      method: 'POST',
      body: JSON.stringify({ simulate_transient_failure: simulateTransientFailure }),
    }),

  listRuns: (token?: string, limit = 20) =>
    request<{ workspace_id: string; items: RunRecord[] }>(`/runs?limit=${limit}`, token),

  getRun: (token: string | undefined, runId: string) =>
    request<{ run: RunRecord; events: RunEvent[] }>(`/runs/${runId}`, token),

  acknowledgeUiActions: (
    runId: string,
    payload: {
      confirmed_actions: string[];
      route: string;
      selected_transaction_id: string | null;
      detail_open: boolean;
    },
  ) =>
    request<{ run: RunRecord; events: RunEvent[] }>(`/runs/${runId}/ui-ack`, undefined, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  downloadMonthlyCsv: async (days = 30): Promise<void> => {
    const token = await getValidAccessToken();
    const headers = new Headers();
    if (token) headers.set('Authorization', `Bearer ${token}`);
    const resp = await fetch(`${API_BASE_URL}/reports/monthly.csv?days=${days}`, { headers });
    if (!resp.ok) throw new Error('Unable to export CSV report.');
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `intentos-report-${days}d.csv`;
    a.click();
    URL.revokeObjectURL(url);
  },
};
