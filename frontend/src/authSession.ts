export interface StoredSession {
  access_token: string;
  refresh_token?: string;
  expires_at?: number; // epoch seconds
  auth_mode: 'supabase' | 'dev';
}

const SESSION_KEY = 'intentos_auth_session';
const SUPABASE_URL = (import.meta.env.VITE_SUPABASE_URL || '').replace(/\/$/, '');
const SUPABASE_KEY = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY || '';

let refreshInFlight: Promise<StoredSession | null> | null = null;

export function loadStoredSession(): StoredSession | null {
  try {
    const raw = localStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as StoredSession;
    return parsed?.access_token ? parsed : null;
  } catch {
    return null;
  }
}

export function saveStoredSession(session: StoredSession): void {
  localStorage.setItem(SESSION_KEY, JSON.stringify(session));
}

export function clearStoredSession(): void {
  localStorage.removeItem(SESSION_KEY);
  localStorage.removeItem('intentos_dev_token');
}

export async function signInWithSupabasePassword(email: string, password: string): Promise<StoredSession> {
  if (!SUPABASE_URL || !SUPABASE_KEY) {
    throw new Error('Authentication service is not configured.');
  }
  let resp: Response;
  try {
    resp = await fetch(`${SUPABASE_URL}/auth/v1/token?grant_type=password`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        apikey: SUPABASE_KEY,
      },
      body: JSON.stringify({ email: email.trim(), password }),
    });
  } catch {
    throw new Error('Unable to reach authentication service. Check your network connection and try again.');
  }

  const data = (await resp.json().catch(() => ({}))) as {
    access_token?: string;
    refresh_token?: string;
    expires_in?: number;
    error_description?: string;
    msg?: string;
  };

  if (!resp.ok || !data.access_token) {
    if (resp.status === 400 || resp.status === 401) {
      throw new Error('Incorrect email or password. Please check your credentials and try again.');
    }
    throw new Error(data.error_description || data.msg || 'Sign-in failed. Please try again.');
  }

  const session: StoredSession = {
    access_token: data.access_token,
    refresh_token: data.refresh_token,
    expires_at: Math.floor(Date.now() / 1000) + (data.expires_in ?? 3600),
    auth_mode: 'supabase',
  };
  saveStoredSession(session);
  return session;
}

export async function getValidAccessToken(): Promise<string | null> {
  const session = loadStoredSession();
  if (!session) return null;

  if (session.auth_mode !== 'supabase' || !session.refresh_token || !session.expires_at) {
    return session.access_token;
  }

  const nowSec = Math.floor(Date.now() / 1000);
  if (session.expires_at - nowSec > 60) {
    return session.access_token;
  }

  if (!refreshInFlight) {
    refreshInFlight = refreshSupabaseSession(session.refresh_token).finally(() => {
      refreshInFlight = null;
    });
  }
  const refreshed = await refreshInFlight;
  return refreshed ? refreshed.access_token : null;
}

async function refreshSupabaseSession(refreshToken: string): Promise<StoredSession | null> {
  if (!SUPABASE_URL || !SUPABASE_KEY) return null;
  try {
    const resp = await fetch(`${SUPABASE_URL}/auth/v1/token?grant_type=refresh_token`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        apikey: SUPABASE_KEY,
      },
      body: JSON.stringify({ refresh_token: refreshToken }),
    });
    if (!resp.ok) {
      clearStoredSession();
      return null;
    }
    const data = (await resp.json()) as {
      access_token?: string;
      refresh_token?: string;
      expires_in?: number;
    };
    if (!data.access_token) {
      clearStoredSession();
      return null;
    }
    const updated: StoredSession = {
      access_token: data.access_token,
      refresh_token: data.refresh_token || refreshToken,
      expires_at: Math.floor(Date.now() / 1000) + (data.expires_in ?? 3600),
      auth_mode: 'supabase',
    };
    saveStoredSession(updated);
    return updated;
  } catch {
    return null;
  }
}
