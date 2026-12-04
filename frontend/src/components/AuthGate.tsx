import { useGSAP } from '@gsap/react';
import gsap from 'gsap';
import { ArrowLeft, ArrowRight, Eye, EyeOff, Loader2, ShieldCheck } from 'lucide-react';
import { lazy, Suspense, useEffect, useRef, useState, type FormEvent } from 'react';

import { api } from '../api';
import { saveStoredSession, signInWithSupabasePassword } from '../authSession';
import type { DemoUser } from '../types';
import { Logo } from '../ui/Logo';

gsap.registerPlugin(useGSAP);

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
  const [transitioningOut, setTransitioningOut] = useState(false);

  const rootRef = useRef<HTMLDivElement>(null);
  const prefersReduced =
    typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // Immediate interactive readiness; subtle compositor entry motion when allowed
  useGSAP(
    () => {
      if (prefersReduced || !rootRef.current) return;
      gsap.from('.login-reveal', {
        y: 16,
        opacity: 0,
        duration: 0.52,
        stagger: 0.06,
        ease: 'power3.out',
        clearProps: 'transform,opacity',
      });
    },
    { scope: rootRef, dependencies: [prefersReduced] },
  );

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

  function completeAuthTransition() {
    if (prefersReduced) {
      onAuthenticated();
      return;
    }
    setTransitioningOut(true);
    window.setTimeout(() => {
      onAuthenticated();
    }, 180);
  }

  async function handleDevSignIn(user: DemoUser) {
    setSigningInId(user.id);
    setError(null);
    try {
      const res = await api.devLogin(user.id, user.workspace_id);
      saveStoredSession({ access_token: res.access_token, auth_mode: 'dev' });
      completeAuthTransition();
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
      completeAuthTransition();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to sign in. Please check your credentials.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div ref={rootRef} className={`login ${transitioningOut ? 'is-exiting' : ''}`}>
      <div className="login-visual">
        <div className="login-reveal">
          <Logo onClick={onNavigateHome} />
        </div>
        <div className="login-reveal" style={{ marginTop: 12 }}>
          <Suspense fallback={<div className="sculpture-stage compact" aria-hidden="true" />}>
            <OrbitalSculpture compact converge={submitting || Boolean(signingInId) || transitioningOut} />
          </Suspense>
        </div>
        <p className="eyebrow login-reveal">Organization access</p>
        <h1 className="login-reveal">Move from intent to certainty.</h1>
        <p className="login-reveal">
          Sign in with your approved workspace account. Your role, workspace membership, and permissions are enforced
          server-side.
        </p>
      </div>

      <div className="login-panel">
        <div className="login-card login-reveal">
          <div className="login-card-top">
            <p className="eyebrow">Workspace</p>
            <span className="pill iris">
              <ShieldCheck size={12} aria-hidden="true" /> Role-enforced
            </span>
          </div>
          <h2>Welcome back.</h2>
          <p className="login-lede">Sign in with your workspace email and password.</p>

          <form onSubmit={handlePasswordSignIn} noValidate>
            <label htmlFor="auth-email">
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
                aria-invalid={Boolean(error)}
                required
              />
            </label>
            <label htmlFor="auth-password">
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
                  aria-invalid={Boolean(error)}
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

            <button
              className="btn btn-primary"
              type="submit"
              disabled={submitting || transitioningOut}
              aria-busy={submitting}
            >
              {submitting ? (
                <>
                  <Loader2 size={15} className="spin" aria-hidden="true" /> Signing in…
                </>
              ) : (
                <>
                  Sign in to workspace <ArrowRight size={16} aria-hidden="true" />
                </>
              )}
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
                      disabled={signingInId !== null || submitting}
                      onClick={() => handleDevSignIn(user)}
                    >
                      <span>{user.name}</span>
                      <span className="pill slate">{user.role}</span>
                    </button>
                  ))}
              </div>
            </div>
          )}

          <button className="back-link back-home" type="button" onClick={onNavigateHome}>
            <ArrowLeft size={14} aria-hidden="true" /> Back to homepage
          </button>
        </div>
      </div>
    </div>
  );
}
