import type {
  DemoUser,
  IntentContext,
  RunEvent,
  RunRecord,
  SessionUser,
  StructuredIntent,
  Ticket,
  Transaction,
} from './types';

export const API_BASE_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '');

async function request<T>(path: string, token?: string | null, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  headers.set('Accept', 'application/json');
  if (init?.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  const resp = await fetch(`${API_BASE_URL}${path}`, { ...init, headers });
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
}

export const api = {
  getHealth: () =>
    request<{ status: string; phase: string; execution_enabled: boolean; auth_mode: string }>('/health'),

  getDemoUsers: () => request<{ dev_auth_enabled: boolean; users: DemoUser[] }>('/auth/demo-users'),

  devLogin: (user_id: string, workspace_id?: string) =>
    request<{ access_token: string; user: DemoUser }>('/auth/dev-login', null, {
      method: 'POST',
      body: JSON.stringify({ user_id, workspace_id }),
    }),

  getMe: (token: string) => request<SessionUser>('/auth/me', token),

  listTransactions: (token: string, params?: { status?: string; search?: string }) => {
    const qs = new URLSearchParams();
    if (params?.status && params.status !== 'all') qs.set('status', params.status);
    if (params?.search) qs.set('search', params.search);
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return request<{ workspace_id: string; items: Transaction[] }>(`/transactions${suffix}`, token);
  },

  listTickets: (token: string) =>
    request<{ workspace_id: string; items: Ticket[] }>('/tickets', token),

  createTicket: (token: string, transaction_id: string, summary: string) =>
    request<{ ticket: Ticket; verified: boolean }>('/tickets', token, {
      method: 'POST',
      body: JSON.stringify({ transaction_id, summary }),
    }),

  interpretIntent: (token: string, text: string, context: IntentContext) =>
    request<StructuredIntent>('/intents/interpret', token, {
      method: 'POST',
      body: JSON.stringify({ text, context }),
    }),

  planRun: (token: string, intent: StructuredIntent, context: IntentContext) =>
    request<{ run: RunRecord; events: RunEvent[] }>('/runs/plan', token, {
      method: 'POST',
      body: JSON.stringify({ intent, context }),
    }),

  approveRun: (token: string, runId: string) =>
    request<{ run: RunRecord; events: RunEvent[] }>(`/runs/${runId}/approve`, token, {
      method: 'POST',
    }),

  executeRun: (token: string, runId: string, simulateTransientFailure = false) =>
    request<{ run: RunRecord; events: RunEvent[] }>(`/runs/${runId}/execute`, token, {
      method: 'POST',
      body: JSON.stringify({ simulate_transient_failure: simulateTransientFailure }),
    }),

  listRuns: (token: string) =>
    request<{ workspace_id: string; items: RunRecord[] }>('/runs', token),

  getRun: (token: string, runId: string) =>
    request<{ run: RunRecord; events: RunEvent[] }>(`/runs/${runId}`, token),
};
