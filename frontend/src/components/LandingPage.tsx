import { useGSAP } from '@gsap/react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { Component, lazy, Suspense, useEffect, useRef, useState, type ReactNode } from 'react';
import { ArrowDown, ArrowRight } from 'lucide-react';

import { Logo } from '../ui/Logo';
import { ConvergenceScene } from './landing/ConvergenceScene';
import { IntentEngineScene } from './landing/IntentEngineScene';
import { ServicesMapScene } from './landing/ServicesMapScene';

gsap.registerPlugin(useGSAP, ScrollTrigger);

const OrbitalSculpture = lazy(() =>
  import('../sculpture/OrbitalSculpture').then((m) => ({ default: m.OrbitalSculpture })),
);

class OrbitBoundary extends Component<{ fallback: ReactNode; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

interface LandingPageProps {
  isSignedIn: boolean;
  onNavigate: (path: string) => void;
}

export function LandingPage({ isSignedIn, onNavigate }: LandingPageProps) {
  const [stuck, setStuck] = useState(false);
  const [converge, setConverge] = useState(false);
  const [ctaActive, setCtaActive] = useState(false);

  const landingRef = useRef<HTMLDivElement>(null);
  const heroRef = useRef<HTMLElement>(null);
  const convergenceRef = useRef<HTMLElement>(null);
  const servicesRef = useRef<HTMLElement>(null);
  const finalCtaRef = useRef<HTMLElement>(null);
  const navProgressRef = useRef<HTMLSpanElement>(null);
  const stuckRef = useRef(false);
  const heroScrollRef = useRef(0);
  const magneticCtaRef = useRef<HTMLButtonElement>(null);

  const [prefersReduced, setPrefersReduced] = useState(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  const [entering, setEntering] = useState(false);
  const entryTimer = useRef<number | null>(null);

  useEffect(() => {
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
    const update = () => setPrefersReduced(reducedMotion.matches);
    reducedMotion.addEventListener('change', update);
    update();
    return () => {
      reducedMotion.removeEventListener('change', update);
      if (entryTimer.current !== null) window.clearTimeout(entryTimer.current);
    };
  }, []);

  // Native scrolling drives the section progress without a continuous ticker.
  useEffect(() => {
    const syncScrollUi = (y: number) => {
      const next = y > 10;
      if (next !== stuckRef.current) {
        stuckRef.current = next;
        setStuck(next);
      }
      if (navProgressRef.current) {
        const doc = document.documentElement;
        const maxScroll = Math.max(1, doc.scrollHeight - window.innerHeight);
        const ratio = Math.min(1, Math.max(0, y / maxScroll));
        navProgressRef.current.style.transform = `scaleX(${ratio.toFixed(4)})`;
      }
    };

    const onScroll = () => syncScrollUi(window.scrollY);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onScroll);
    return () => {
      window.removeEventListener('scroll', onScroll);
      window.removeEventListener('resize', onScroll);
    };
  }, []);

  // Pause Scene 5 orbital CSS motif whenever offscreen
  useEffect(() => {
    const el = finalCtaRef.current;
    if (!el || prefersReduced || typeof IntersectionObserver === 'undefined') {
      setCtaActive(false);
      return;
    }
    const io = new IntersectionObserver(
      ([entry]) => setCtaActive(entry.isIntersecting),
      { threshold: 0.1 },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [prefersReduced]);

  // Scoped GSAP & ScrollTrigger choreography across all 5 scenes
  useGSAP(
    () => {
      if (prefersReduced || !landingRef.current) return;

      // Scene 1: Coordinated hero masked headline & supporting copy (overlapping timings, immediately interactive)
      const entrance = gsap.timeline();
      entrance.from('.hero .hero-mask-span', {
        yPercent: 104,
        duration: 0.76,
        stagger: 0.085,
        ease: 'power3.out',
        force3D: true,
        clearProps: 'transform',
      }, 0);
      entrance
        .from('.landing-nav > :is(nav, .brand)', { opacity: 0.55, y: -5, duration: 0.40, clearProps: 'opacity,transform' }, 0)
        .from('.hero .hero-stagger', {
          y: 10, opacity: 0.25, duration: 0.48, stagger: 0.07,
          ease: 'power2.out', clearProps: 'opacity,transform',
        }, 0.16)
        .from('.hero-stage', {
          scale: 0.94, y: 14, opacity: 0.38, duration: 0.78,
          ease: 'power2.out', clearProps: 'opacity,transform',
        }, 0.06)
        .from('.hero-ambient', { opacity: 0.12, duration: 0.95, clearProps: 'opacity' }, 0);
      gsap.from('.site-footer > *', {
        y: 8, opacity: 0.45, duration: 0.38, stagger: 0.06, clearProps: 'opacity,transform',
        scrollTrigger: { trigger: '.site-footer', start: 'top 94%', once: true },
      });

      // Single hero transform parallax synced with sculptural rotation
      if (heroRef.current) {
        gsap.to('.hero-copy', {
          y: -26,
          ease: 'none',
          force3D: true,
          scrollTrigger: {
            trigger: heroRef.current,
            start: 'top top',
            end: 'bottom top',
            scrub: true,
            onUpdate: (self) => {
              heroScrollRef.current = self.progress;
            },
          },
        });
      }

      // Scene 2: One-shot progressive SVG convergence animation (avoids per-scroll SVG repaints)
      if (convergenceRef.current) {
        const ghostPaths = gsap.utils.toArray<SVGPathElement>('.conv-ghost-path', convergenceRef.current);
        const validPath = convergenceRef.current.querySelector<SVGPathElement>('.conv-valid-path');
        const pulseDot = convergenceRef.current.querySelector<SVGCircleElement>('.conv-pulse-dot');
        const ghostNodes = gsap.utils.toArray<SVGGElement>('.conv-ghost-node', convergenceRef.current);
        const spineNodes = gsap.utils.toArray<SVGGElement>('.conv-spine-node, .conv-dest-node', convergenceRef.current);

        ghostPaths.forEach((p) => {
          const len = p.getTotalLength();
          gsap.set(p, { strokeDasharray: len, strokeDashoffset: len, opacity: 0.55 });
        });
        if (validPath) {
          const vlen = validPath.getTotalLength();
          gsap.set(validPath, { strokeDasharray: vlen, strokeDashoffset: vlen });
        }
        if (pulseDot) {
          gsap.set(pulseDot, { opacity: 0, attr: { cx: 76 } });
        }
        gsap.set(spineNodes, { opacity: 0.45, scale: 0.96, transformOrigin: 'center center' });

        const convTl = gsap.timeline({
          scrollTrigger: {
            trigger: convergenceRef.current,
            start: 'top 78%',
            once: true,
          },
        });

        convTl
          .to(ghostPaths, { strokeDashoffset: 0, duration: 0.8, stagger: 0.08, ease: 'power2.out' }, 0)
          .to(validPath, { strokeDashoffset: 0, duration: 0.9, ease: 'power3.inOut' }, 0.22)
          .to(ghostPaths, { opacity: 0.34, duration: 0.4 }, 0.65)
          .to(ghostNodes, { opacity: 0.52, duration: 0.4 }, 0.65)
          .to(spineNodes, { opacity: 1, scale: 1, stagger: 0.09, duration: 0.42, ease: 'power2.out' }, 0.42);

        if (pulseDot) {
          convTl
            .to(pulseDot, { opacity: 0.95, duration: 0.15 }, 0.35)
            .to(pulseDot, { attr: { cx: 838 }, duration: 1.0, ease: 'power2.inOut' }, 0.35)
            .to(pulseDot, { opacity: 0, duration: 0.2 }, 1.25);
        }
      }

      // Scroll-triggered masked editorial heading reveals across Scenes 2-4
      const maskedHeadings = gsap.utils.toArray<HTMLElement>('.masked-heading', landingRef.current);
      maskedHeadings.forEach((heading) => {
        const lines = heading.querySelectorAll('.mask-line');
        if (lines.length === 0) return;
        gsap.from(lines, {
          yPercent: 105,
          duration: 0.65,
          stagger: 0.08,
          ease: 'power3.out',
          force3D: true,
          clearProps: 'transform',
          scrollTrigger: {
            trigger: heading,
            start: 'top 84%',
            once: true,
          },
        });
      });

      // Scene 4: Connected Services orbital tether draw on viewport entry
      if (servicesRef.current) {
        const tethers = gsap.utils.toArray<SVGLineElement>('.service-tether', servicesRef.current);
        tethers.forEach((line) => {
          const len = line.getTotalLength();
          gsap.set(line, { strokeDasharray: len, strokeDashoffset: len });
        });

        gsap.to(tethers, {
          strokeDashoffset: 0,
          duration: 0.8,
          stagger: 0.07,
          ease: 'power3.out',
          scrollTrigger: {
            trigger: servicesRef.current,
            start: 'top 76%',
            once: true,
          },
        });
      }

      // Scene 5: Final CTA masked typography reveal
      if (finalCtaRef.current) {
        gsap.from('.scene-cta .cta-mask-span', {
          yPercent: 102,
          duration: 0.72,
          stagger: 0.09,
          ease: 'power3.out',
          force3D: true,
          clearProps: 'transform',
          scrollTrigger: {
            trigger: finalCtaRef.current,
            start: 'top 80%',
            once: true,
          },
        });
      }

    },
    { scope: landingRef, dependencies: [prefersReduced], revertOnUpdate: true },
  );

  // Subtle magnetic CTA interaction (desktop mouse only, disabled under reduced motion)
  const handleMagneticMove = (e: React.PointerEvent<HTMLButtonElement>) => {
    if (prefersReduced || e.pointerType !== 'mouse') return;
    const btn = magneticCtaRef.current;
    if (!btn) return;
    const rect = btn.getBoundingClientRect();
    const dx = ((e.clientX - rect.left) / rect.width - 0.5) * 8;
    const dy = ((e.clientY - rect.top) / rect.height - 0.5) * 6;
    btn.style.transform = `translate3d(${dx.toFixed(1)}px, ${dy.toFixed(1)}px, 0)`;
  };

  const resetMagnetic = () => {
    setConverge(false);
    if (magneticCtaRef.current) {
      magneticCtaRef.current.style.transform = '';
    }
  };

  const scrollBehavior = prefersReduced ? 'auto' : 'smooth';
  const go = (id: string) => {
    document.getElementById(id)?.scrollIntoView({ behavior: scrollBehavior });
  };
  const scrollToTop = () => window.scrollTo({ top: 0, behavior: scrollBehavior });

  const entryPath = isSignedIn ? '/app/overview' : '/login';
  const entryLabel = 'Enter the Intent Studio';
  const enter = (animate = false) => {
    if (entryTimer.current !== null) return;
    if (!animate || prefersReduced) {
      onNavigate(entryPath);
      return;
    }
    setEntering(true);
    entryTimer.current = window.setTimeout(() => onNavigate(entryPath), 550);
  };

  const orbitStill = (
    <div className="sculpture-stage">
      <img className="orbit-still" src="/orbit-still.png" width="540" height="460" alt="" />
    </div>
  );

  return (
    <div ref={landingRef} className="landing">
      <a className="skip-link" href="#problem">
        Skip to content
      </a>

      <header className={`landing-nav ${stuck ? 'is-stuck' : ''}`}>
        <Logo onClick={scrollToTop} />
        <nav aria-label="Primary sections">
          <button type="button" className="landing-section-link" onClick={() => go('problem')}>
            Why
          </button>
          <button type="button" className="landing-section-link" onClick={() => go('how')}>
            How it works
          </button>
          <button type="button" className="landing-section-link" onClick={() => go('capabilities')}>
            Services &amp; Trust
          </button>
          <div className="landing-entry-actions">
            {!isSignedIn && (
              <button type="button" onClick={() => enter()}>
                Sign in
              </button>
            )}
            <button type="button" className="btn btn-primary" onClick={() => enter(true)}>
              {entryLabel}
            </button>
          </div>
        </nav>
        <span ref={navProgressRef} className="landing-nav-progress" aria-hidden="true" />
      </header>

      {/* Scene 1: Cinematic Hero */}
      <section ref={heroRef} className="hero">
        <div className="hero-ambient" aria-hidden="true" />
        <div className="hero-copy">
          <p className="eyebrow hero-stagger">Intent-native navigation</p>
          <h1>
            <span className="mask-clip">
              <span className="hero-mask-span">The web,</span>
            </span>
            <span className="mask-clip">
              <span className="hero-mask-span">on your terms.</span>
            </span>
          </h1>
          <p className="tagline hero-stagger">Your goals. Not menus.</p>
          <p className="lede hero-stagger">
            Describe what you want to do. IntentOS finds a valid workflow, runs it within your permissions, and shows what it verified.
          </p>
          <div className="hero-actions hero-stagger">
            <button
              ref={magneticCtaRef}
              type="button"
              className="btn btn-primary btn-magnetic"
              onPointerMove={handleMagneticMove}
              onMouseEnter={() => setConverge(true)}
              onMouseLeave={resetMagnetic}
              onFocus={() => setConverge(true)}
              onBlur={resetMagnetic}
              onClick={() => enter(true)}
            >
              {entryLabel} <ArrowRight size={16} aria-hidden="true" />
            </button>
            <button type="button" className="btn btn-ghost" onClick={() => go('how')}>
              See how it works
            </button>
          </div>
        </div>

        <div
          className={entering ? 'hero-stage orbit-entering' : 'hero-stage'}
          onPointerMove={(event) => {
            if (prefersReduced) return;
            const stage = event.currentTarget;
            const bounds = stage.getBoundingClientRect();
            stage.style.setProperty('--orbit-tilt', ((event.clientX - bounds.left) / bounds.width - 0.5) * 36 + 'deg');
          }}
          onPointerLeave={(event) => event.currentTarget.style.removeProperty('--orbit-tilt')}
        >
          {!prefersReduced ? (
            <OrbitBoundary fallback={orbitStill}>
              <Suspense fallback={orbitStill}>
                <OrbitalSculpture converge={converge || entering} scrollProgressRef={heroScrollRef} />
              </Suspense>
            </OrbitBoundary>
          ) : orbitStill}
        </div>

        <button
          type="button"
          className="scroll-cue"
          onClick={() => go('problem')}
          aria-label="Scroll to navigation convergence section"
        >
          <span className="mono">Scroll</span>
          <ArrowDown size={13} aria-hidden="true" />
        </button>
      </section>

      {/* Scene 2: Navigation Convergence */}
      <ConvergenceScene sectionRef={convergenceRef} />

      {/* Scene 3: The Intent Engine */}
      <IntentEngineScene />

      {/* Scene 4: Connected Services */}
      <ServicesMapScene sectionRef={servicesRef} />

      {/* Scene 5: Final CTA */}
      <section ref={finalCtaRef} className="section scene-cta" id="cta" aria-labelledby="final-cta-heading">
        <div className="cta-grid">
          <div className="cta-editorial">
            <p className="eyebrow">04 · Begin</p>
            <h2 id="final-cta-heading">
              <span className="mask-clip">
                <span className="cta-mask-span">Less navigation.</span>
              </span>
              <span className="mask-clip">
                <span className="cta-mask-span">More accomplished.</span>
              </span>
            </h2>
            <div className="cta-trust-row">
              <span>Server-enforced permissions</span>
              <span>Exact-scope approvals</span>
              <span>Dual server + UI verification</span>
            </div>
            <div className="hero-actions" style={{ marginTop: 28 }}>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => enter(true)}
              >
                {entryLabel} <ArrowRight size={16} aria-hidden="true" />
              </button>
            </div>
          </div>

          {/* Restrained architectural orbital line motif */}
          <svg
            className={`cta-motif ${ctaActive ? 'is-active' : ''}`}
            viewBox="0 0 240 240"
            fill="none"
            aria-hidden="true"
          >
            <circle cx="120" cy="120" r="88" stroke="#292234" strokeWidth="1" />
            <ellipse
              className="cta-motif-orbit-a"
              cx="120"
              cy="120"
              rx="88"
              ry="34"
              transform="rotate(-24 120 120)"
              stroke="#5E4D8A"
              strokeWidth="1.2"
            />
            <ellipse
              className="cta-motif-orbit-b"
              cx="120"
              cy="120"
              rx="88"
              ry="34"
              transform="rotate(28 120 120)"
              stroke="#B69AF7"
              strokeOpacity="0.65"
              strokeWidth="1.2"
            />
            <circle cx="120" cy="120" r="5" fill="#D8C9FF" />
          </svg>
        </div>
      </section>

      <footer className="site-footer" data-testid="site-footer">
        <div className="footer-brand">
          <Logo />
          <p className="tagline-foot">Your goals. Not menus.</p>
          <p>
            IntentOS understands objectives, computes the shortest valid workflow, enforces permissions, verifies
            outcomes, and records an auditable trail.
          </p>
        </div>
        <nav aria-label="Footer product links">
          <p className="eyebrow">Product</p>
          <a href="#problem">Convergence</a>
          <a href="#how">How it works</a>
          <a href="#plan-reuse">Workflow example</a>
          <a href="#capabilities">Services &amp; Trust</a>
        </nav>
        <nav aria-label="Footer workspace links">
          <p className="eyebrow">Workspace</p>
          <a href={entryPath}>{entryLabel}</a>
        </nav>
      </footer>
    </div>
  );
}
