import { lazy, Suspense, useEffect, useState } from 'react';
import { ArrowRight, CheckCircle2, FileBarChart, History, LockKeyhole, Package, ShieldCheck, Ticket, Wallet } from 'lucide-react';

import { Logo } from '../ui/Logo';
import { Reveal } from '../ui/Reveal';

const OrbitalSculpture = lazy(() =>
  import('../sculpture/OrbitalSculpture').then((m) => ({ default: m.OrbitalSculpture })),
);

interface LandingPageProps {
  isSignedIn: boolean;
  onNavigate: (path: string) => void;
}

const PROCESS = [
  ['Understand', 'Read the objective against your current view, selected records, and workspace role.'],
  ['Plan', 'Compute the shortest valid workflow across registered application actions.'],
  ['Authorize', 'Always enforce permissions. Only human approval is skipped for permitted read-only paths; writes wait for confirmation.'],
  ['Execute', 'Update real application state — routes, filters, selections, and authorized backend updates.'],
  ['Verify', 'Confirm both database state and visible application state independently before finishing.'],
] as const;

export function LandingPage({ isSignedIn, onNavigate }: LandingPageProps) {
  const [stuck, setStuck] = useState(false);
  const [converge, setConverge] = useState(false);

  useEffect(() => {
    const onScroll = () => setStuck(window.scrollY > 8);
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  const go = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth' });

  const enter = () => {
    setConverge(true);
    window.setTimeout(() => {
      onNavigate(isSignedIn ? '/app/overview' : '/login');
    }, 520);
  };

  return (
    <div className="landing">
      <a className="skip-link" href="#problem">
        Skip to content
      </a>

      <header className={`landing-nav ${stuck ? 'is-stuck' : ''}`}>
        <Logo onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })} />
        <nav>
          <button type="button" onClick={() => go('problem')}>
            Why
          </button>
          <button type="button" onClick={() => go('how')}>
            How it works
          </button>
          <button type="button" onClick={() => go('capabilities')}>
            Services &amp; Trust
          </button>
          <button type="button" onClick={() => onNavigate(isSignedIn ? '/app/overview' : '/login')}>
            {isSignedIn ? 'Workspace' : 'Sign in'}
          </button>
          <button
            type="button"
            className="btn btn-primary"
            onMouseEnter={() => setConverge(true)}
            onMouseLeave={() => setConverge(false)}
            onFocus={() => setConverge(true)}
            onBlur={() => setConverge(false)}
            onClick={enter}
          >
            Enter IntentOS
          </button>
        </nav>
      </header>

      <section className="hero">
        <div>
          <p className="eyebrow">Intent-native navigation</p>
          <h1>
            <span>The web,</span>
            <span>on your terms.</span>
          </h1>
          <p className="tagline">Your goals. Not menus.</p>
          <p className="lede">
            Describe what you want to accomplish. IntentOS finds the shortest valid workflow and makes it happen.
          </p>
          <div className="hero-actions">
            <button
              type="button"
              className="btn btn-primary"
              onMouseEnter={() => setConverge(true)}
              onMouseLeave={() => setConverge(false)}
              onFocus={() => setConverge(true)}
              onBlur={() => setConverge(false)}
              onClick={enter}
            >
              Enter IntentOS <ArrowRight size={16} />
            </button>
            <button type="button" className="btn btn-ghost" onClick={() => go('how')}>
              See how it works
            </button>
          </div>
        </div>
        <Suspense fallback={<div className="sculpture-stage" aria-hidden="true" />}>
          <OrbitalSculpture converge={converge} />
        </Suspense>
      </section>

      <Reveal className="section" id="problem">
        <h2>The web makes you find your way.</h2>
        <p className="sub">
          Traditional navigation forces operators through a chain of menus. IntentOS collapses those hops into one stated objective.
        </p>
        <div className="path-grid">
          <div className="path-col">
            <p className="eyebrow">Traditional</p>
            <ol>
              {['Menu', 'Page', 'Search', 'Filter', 'Select', 'Action'].map((s, i) => (
                <li key={s} style={{ animationDelay: `${i * 70}ms` }}>
                  <span className="step-index">0{i + 1}</span>
                  <b>{s}</b>
                  {i < 5 && (
                    <span className="path-arrow" aria-hidden="true">
                      →
                    </span>
                  )}
                </li>
              ))}
            </ol>
          </div>
          <div className="path-vs">VS</div>
          <div className="path-col intent-path">
            <p className="eyebrow">IntentOS</p>
            <ol>
              {['Objective', 'Optimized workflow', 'Verified outcome'].map((s, i) => (
                <li key={s} style={{ animationDelay: `${i * 90}ms` }}>
                  <span className="step-index">0{i + 1}</span>
                  <b>{s}</b>
                </li>
              ))}
            </ol>
          </div>
        </div>
        <div className="converge-viz" aria-hidden="true">
          <svg viewBox="0 0 800 120" preserveAspectRatio="none">
            <path className="ghost" d="M20 18 C 210 18, 250 60, 780 60" />
            <path className="ghost" d="M20 42 C 190 48, 260 78, 780 60" />
            <path className="ghost" d="M20 100 C 200 100, 250 62, 780 60" />
            <path className="valid" d="M20 60 C 240 60, 320 60, 780 60" />
          </svg>
          <span className="converge-caption">Multiple possible routes converge into one valid, permissioned path.</span>
        </div>
      </Reveal>

      <Reveal className="section" id="how">
        <h2>How IntentOS works</h2>
        <p className="sub">
          Authorization is always enforced. Only human approval is skipped for permitted read-only actions.
        </p>
        <div className="process-rail">
          {PROCESS.map(([t, d], i) => (
            <article key={t}>
              <span className="step-index">0{i + 1}</span>
              <h3>{t}</h3>
              <p>{d}</p>
            </article>
          ))}
        </div>
        <div className="aside-notes">
          <span>Permissions enforced on every action</span>
          <span>Sensitive writes wait for exact-scope approval</span>
          <span>Ambiguity asks for clarification, never guesses</span>
          <span>Failures recover safely and record audit history</span>
        </div>
      </Reveal>

      <Reveal className="section" id="capabilities">
        <h2>Connected services &amp; trust</h2>
        <p className="sub">
          Products, Payments, Support, and Reports are integrated service adapters sharing one planner, permission boundary, and audit log. Additional services plug in through the same action contract.
        </p>
        <div className="services">
          <article>
            <Package size={18} />
            <h3>Products</h3>
            <p>Catalogue search, budget constraints, and side-by-side product comparison.</p>
          </article>
          <article>
            <Wallet size={18} />
            <h3>Payments</h3>
            <p>Direct reference lookup, failure diagnosis, and linked support tickets.</p>
          </article>
          <article>
            <Ticket size={18} />
            <h3>Support</h3>
            <p>Approval-gated ticket creation, resolution, and duplicate prevention.</p>
          </article>
          <article>
            <FileBarChart size={18} />
            <h3>Reports</h3>
            <p>Calendar-month operational aggregates and authorized CSV export.</p>
          </article>
        </div>

        <div className="compare" style={{ marginTop: 28 }}>
          <article>
            <p className="eyebrow">Illustrative navigation comparison</p>
            <div className="stat">Multi-hop → 1</div>
            <p className="muted">
              A typical cross-service lookup (open Payments, search record, open Support, trace ticket) collapses from multiple menu switches into one stated objective.
            </p>
          </article>
          <article>
            <p className="eyebrow">Trust &amp; verification</p>
            <div className="stat">2 layers</div>
            <p className="muted">
              Server data execution and client UI state transitions are verified independently before recording the audit trail.
            </p>
          </article>
        </div>
        <p className="footnote">
          Benchmark latencies and exact step counts are measured across the live synthetic workspace in the project evaluation suite.
        </p>

        <div className="trust" style={{ marginTop: '24px' }}>
          <article>
            <LockKeyhole size={16} />
            <h3>Permission-aware</h3>
            <p>Every action is validated server-side against your authenticated workspace role.</p>
          </article>
          <article>
            <ShieldCheck size={16} />
            <h3>Exact-scope approval</h3>
            <p>Writes present exact target records and counts for review before execution.</p>
          </article>
          <article>
            <CheckCircle2 size={16} />
            <h3>Verified outcomes</h3>
            <p>Server data and client UI state are checked independently before finishing.</p>
          </article>
          <article>
            <History size={16} />
            <h3>Safe recovery &amp; audit</h3>
            <p>Transient interruptions retry safely while objectives and mutations persist in Activity.</p>
          </article>
        </div>
      </Reveal>

      <footer className="site-footer">
        <div>
          <Logo />
          <p className="tagline-foot">Your goals. Not menus.</p>
          <p>
            IntentOS understands objectives, computes the shortest valid workflow, enforces permissions, verifies outcomes, and records an auditable trail.
          </p>
        </div>
        <nav>
          <p className="eyebrow">Product</p>
          <button type="button" onClick={() => go('how')}>
            How it works
          </button>
          <button type="button" onClick={() => go('capabilities')}>
            Services &amp; Trust
          </button>
        </nav>
        <nav>
          <p className="eyebrow">Workspace</p>
          <button type="button" onClick={() => onNavigate('/login')}>
            Sign in
          </button>
          <button type="button" onClick={enter}>
            Enter IntentOS
          </button>
        </nav>
      </footer>
    </div>
  );
}
