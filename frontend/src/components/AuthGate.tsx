import { useEffect, useState } from 'react';

import { api } from '../api';
import { saveStoredSession, signInWithSupabasePassword } from '../authSession';
import type { DemoUser } from '../types';
import { BrandMark } from './BrandMark';

interface AuthGateProps {
  onAuthenticated: () => void;
  onNavigateHome: () => void;
}

export function AuthGate({ onAuthenticated, onNavigateHome }: AuthGateProps) {
  const [devAuthEnabled, setDevAuthEnabled] = useState(false);
  const [users, setUsers] = useState<DemoUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [signingInId, setSigningInId] = useState<string | null>(null);
  const [email, setEmail] = useState('');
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
      saveStoredSession({ access_token: res.access_token, auth_mode: 'dev' });
      onAuthenticated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sign-in failed.');
    } finally {
      setSigningInId(null);
    }
  }

  async function handlePasswordSignIn(e: React.FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await signInWithSupabasePassword(email, password);
      onAuthenticated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to sign in. Please try again.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="auth-shell">
      <div className="auth-card">
        <div className="auth-header">
          <a
            href="/"
            onClick={(e) => {
              e.preventDefault();
              onNavigateHome();
            }}
          >
            <BrandMark variant="flat" size={34} />
          </a>
          <div>
            <p className="eyebrow">WORKSPACE ACCESS</p>
            <h1>Sign in to IntentOS</h1>
          </div>
        </div>

        {error && (
          <div className="alert-banner danger" role="alert">
            {error}
          </div>
        )}

        {loading ? (
          <p className="muted-copy">Preparing sign-in…</p>
        ) : devAuthEnabled ? (
          <>
            <p className="muted-copy">
              Local development sign-in is active. Select a workspace role to continue.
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
          <form onSubmit={handlePasswordSignIn} className="stack-form">
            <p className="muted-copy">
              Enter your workspace email and password to continue.
            </p>
            <label className="field-label" htmlFor="auth-email">
              Email address
            </label>
            <input
              id="auth-email"
              type="email"
              className="input"
              autoComplete="email"
              placeholder="you@company.com"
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
              autoComplete="current-password"
              placeholder="Enter your password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
            <button type="submit" className="btn-primary" disabled={submitting}>
              {submitting ? 'Signing in…' : 'Sign in'}
            </button>
          </form>
        )}

        <div style={{ marginTop: 18 }}>
          <button type="button" className="btn-link" onClick={onNavigateHome}>
            ← Back to homepage
          </button>
        </div>
      </div>
    </div>
  );
}
