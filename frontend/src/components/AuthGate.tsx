import { useEffect, useState } from 'react';

import { api } from '../api';
import type { DemoUser } from '../types';
import { BrandMark } from './BrandMark';

interface AuthGateProps {
  onAuthenticated: (token: string) => void;
}

const SUPABASE_URL = (import.meta.env.VITE_SUPABASE_URL || '').replace(/\/$/, '');
const SUPABASE_KEY = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY || '';

export function AuthGate({ onAuthenticated }: AuthGateProps) {
  const [devAuthEnabled, setDevAuthEnabled] = useState(false);
  const [users, setUsers] = useState<DemoUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [signingInId, setSigningInId] = useState<string | null>(null);
  const [email, setEmail] = useState('operator@intentos.local');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api
      .getDemoUsers()
      .then((res) => {
        if (!active) return;
        setDevAuthEnabled(res.dev_auth_enabled);
        setUsers(res.users);
        setLoading(false);
      })
      .catch((err: Error) => {
        if (!active) return;
        setError(err.message);
        setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleDevSignIn(user: DemoUser) {
    setSigningInId(user.id);
    setError(null);
    try {
      const res = await api.devLogin(user.id, user.workspace_id);
      onAuthenticated(res.access_token);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sign-in failed');
    } finally {
      setSigningInId(null);
    }
  }

  async function handleSupabaseSignIn(e: React.FormEvent) {
    e.preventDefault();
    if (!SUPABASE_URL || !SUPABASE_KEY) {
      setError('Frontend Supabase environment variables are not configured.');
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const resp = await fetch(`${SUPABASE_URL}/auth/v1/token?grant_type=password`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          apikey: SUPABASE_KEY,
        },
        body: JSON.stringify({ email: email.trim(), password }),
      });
      const payload = (await resp.json()) as { access_token?: string; error_description?: string; msg?: string };
      if (!resp.ok || !payload.access_token) {
        throw new Error(payload.error_description || payload.msg || 'Invalid email or password.');
      }
      onAuthenticated(payload.access_token);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Supabase authentication failed.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="auth-shell">
      <div className="auth-card">
        <div className="auth-header">
          <BrandMark variant="flat" size={34} />
          <div>
            <p className="eyebrow">INTENTOS / WORKSPACE ACCESS</p>
            <h1>Sign in to IntentOS</h1>
          </div>
        </div>

        {error && (
          <div className="alert-banner danger" role="alert">
            {error}
          </div>
        )}

        {loading ? (
          <p className="muted-copy">Checking authentication configuration…</p>
        ) : devAuthEnabled ? (
          <>
            <p className="muted-copy">
              Dev-fallback session authentication is active. Select a synthetic role below — the backend issues a
              signed token and enforces RBAC and workspace isolation on every request.
            </p>
            <div className="demo-user-grid">
              {users.map((user) => (
                <button
                  key={user.id}
                  type="button"
                  className="demo-user-btn"
                  disabled={signingInId !== null}
                  onClick={() => handleDevSignIn(user)}
                >
                  <div className="demo-user-top">
                    <strong>{user.name}</strong>
                    <span className={`badge role-${user.role}`}>{user.role}</span>
                  </div>
                  <span className="mono-sub">{user.email}</span>
                  <span className="muted-sub">{user.workspace_name}</span>
                </button>
              ))}
            </div>
          </>
        ) : (
          <form onSubmit={handleSupabaseSignIn} className="stack-form">
            <p className="muted-copy">
              Sign in with your Supabase Auth credentials. Workspace role and permissions are verified server-side
              from PostgreSQL memberships.
            </p>
            <label className="field-label" htmlFor="auth-email">
              Email
            </label>
            <input
              id="auth-email"
              type="email"
              className="input"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
            <label className="field-label" htmlFor="auth-password">
              Password
            </label>
            <input
              id="auth-password"
              type="password"
              className="input"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
            <div className="chip-row">
              {['admin@intentos.local', 'operator@intentos.local', 'viewer@intentos.local', 'isolated@intentos.local'].map(
                (demoEmail) => (
                  <button
                    key={demoEmail}
                    type="button"
                    className="chip"
                    onClick={() => setEmail(demoEmail)}
                  >
                    {demoEmail}
                  </button>
                ),
              )}
            </div>
            <button type="submit" className="btn-primary" disabled={submitting}>
              {submitting ? 'Signing in…' : 'Sign in with Supabase'}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
