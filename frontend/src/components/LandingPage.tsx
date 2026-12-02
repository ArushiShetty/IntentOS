import { motion, useReducedMotion } from 'motion/react';

import { BrandMark } from './BrandMark';

interface LandingPageProps {
  isSignedIn: boolean;
  onNavigate: (path: string) => void;
}

export function LandingPage({ isSignedIn, onNavigate }: LandingPageProps) {
  const shouldReduceMotion = useReducedMotion();

  return (
    <div className="app-shell">
      <header className="topbar">
        <a
          href="/"
          className="brand"
          onClick={(e) => {
            e.preventDefault();
            onNavigate('/');
          }}
        >
          <BrandMark variant="flat" size={28} />
          <span>IntentOS</span>
        </a>

        <div className="topbar-right">
          {isSignedIn ? (
            <button type="button" className="btn-primary" onClick={() => onNavigate('/app/intent')}>
              Open Workspace ↗
            </button>
          ) : (
            <button type="button" className="btn-primary" onClick={() => onNavigate('/login')}>
              Sign in
            </button>
          )}
        </div>
      </header>

      <main className="main-wrap">
        <section className="hero-panel">
          <div>
            <p className="eyebrow">INTENT-NATIVE OPERATIONS</p>
            <h1>
              Your goals.
              <br />
              Not menus.
            </h1>
            <p className="lead">
              State what needs to happen across payment operations, support triage, reporting, and product
              comparisons. IntentOS plans the shortest verified path, enforces role permissions, and
              confirms every outcome.
            </p>
            <div className="action-bar">
              <button
                type="button"
                className="btn-primary"
                onClick={() => onNavigate(isSignedIn ? '/app/intent' : '/login')}
              >
                {isSignedIn ? 'Launch Intent Studio ↗' : 'Sign in to Workspace ↗'}
              </button>
            </div>
          </div>

          <motion.div
            className="hero-mark-wrap"
            animate={shouldReduceMotion ? {} : { y: [0, -6, 0] }}
            transition={{ duration: 6, repeat: Infinity, ease: 'easeInOut' }}
          >
            <BrandMark variant="chrome" size={180} />
          </motion.div>
        </section>

        <section className="metrics-grid" aria-label="Core capabilities" style={{ marginTop: 20 }}>
          <div className="metric-card">
            <span className="eyebrow">READ &amp; INVESTIGATE</span>
            <strong>Automatic execution</strong>
            <span className="muted-sub">Safe read-only goals interpret, plan, and verify in one step.</span>
          </div>
          <div className="metric-card">
            <span className="eyebrow">SCOPED WRITES</span>
            <strong>Explicit approval</strong>
            <span className="muted-sub">Preview exact affected records before any ticket is created.</span>
          </div>
          <div className="metric-card">
            <span className="eyebrow">ROLE ENFORCEMENT</span>
            <strong>Server-verified access</strong>
            <span className="muted-sub">Read-only viewers and cross-workspace requests are blocked.</span>
          </div>
          <div className="metric-card">
            <span className="eyebrow">AUDITABILITY</span>
            <strong>Verified history</strong>
            <span className="muted-sub">Every action is checked in the database and logged in sequence.</span>
          </div>
        </section>
      </main>
    </div>
  );
}
