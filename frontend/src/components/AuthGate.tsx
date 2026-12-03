import { ArrowLeft, ArrowRight, Eye, EyeOff } from 'lucide-react';
import { lazy, Suspense, useEffect, useState, type FormEvent } from 'react';

import { api } from '../api';
import { saveStoredSession, signInWithSupabasePassword } from '../authSession';
import type { DemoUser } from '../types';
import { Logo } from '../ui/Logo';

const OrbitalSculpture = lazy(() =>
  import('../sculpture/OrbitalSculpture').then((m) => ({ default: m.OrbitalSculpture })),
);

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
  const [show, setShow] = useState(false);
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

  async function handlePasswordSignIn(e: FormEvent) {
    e.preventDefault();
    const trimmed = email.trim();
    if (!trimmed || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmed)) {
      setError('Enter a valid approved work email.');
      return;
    }
    if (!password) {
      setError('Enter your password.');
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await signInWithSupabasePassword(trimmed, password);
      onAuthenticated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to sign in. Please check your credentials.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="login">
      <div className="login-visual">
        <Logo onClick={onNavigateHome} />
        <Suspense fallback={<div className="sculpture-stage compact" aria-hidden="true" />}>
          <OrbitalSculpture compact />
        </Suspense>
        <p className="eyebrow">Organization access</p>
        <h1>Move from intent to certainty.</h1>
        <p>
          Sign in with your approved workspace account. Your role, workspace membership, and permissions are enforced server-side.
        </p>
      </div>

      <div className="login-panel">
        <div className="login-card">
          <p className="eyebrow">Workspace</p>
          <h2>Welcome back.</h2>
          <p className="login-lede">Sign in with your workspace email and password.</p>

          <form onSubmit={handlePasswordSignIn}>
            <label>
              Work email
              <input
                id="auth-email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value);
                  setError(null);
                }}
                placeholder="you@company.com"
                required
              />
            </label>
            <label>
              Password
              <span className="password-row">
                <input
                  id="auth-password"
                  type={show ? 'text' : 'password'}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    setError(null);
                  }}
                  placeholder="Enter your password"
                  required
                />
                <button
                  type="button"
                  onClick={() => setShow(!show)}
                  aria-label={show ? 'Hide password' : 'Show password'}
                >
                  {show ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </span>
            </label>

            {error && (
              <div className="form-error" role="alert">
                {error}
              </div>
            )}

            <button className="btn btn-primary" type="submit" disabled={submitting} aria-busy={submitting}>
              {submitting ? 'Signing in…' : 'Sign in to workspace'} <ArrowRight size={16} />
            </button>
          </form>

          {!loading && devAuthEnabled && users.length > 0 && (
            <div className="login-eval">
              <p className="eyebrow">Local development access</p>
              <div className="eval-row">
                {users
                  .filter((u) => u.role !== 'admin')
                  .map((user) => (
                    <button
                      key={user.id}
                      type="button"
                      className="btn btn-ghost"
                      disabled={signingInId !== null}
                      onClick={() => handleDevSignIn(user)}
                    >
                      <span>{user.name}</span>
                      <span className="pill slate">{user.role}</span>
                    </button>
                  ))}
              </div>
            </div>
          )}

          <button className="back-link" type="button" onClick={onNavigateHome}>
            <ArrowLeft size={14} /> Back to homepage
          </button>
        </div>
      </div>
    </div>
  );
}
