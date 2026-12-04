import { useGSAP } from '@gsap/react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import Lenis from 'lenis';
import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { ArrowDown, ArrowRight } from 'lucide-react';

import { Logo } from '../ui/Logo';
import { ConvergenceScene } from './landing/ConvergenceScene';
import { IntentEngineScene } from './landing/IntentEngineScene';
import { ServicesMapScene } from './landing/ServicesMapScene';

gsap.registerPlugin(useGSAP, ScrollTrigger);

const OrbitalSculpture = lazy(() =>
  import('../sculpture/OrbitalSculpture').then((m) => ({ default: m.OrbitalSculpture })),
);

interface LandingPageProps {
  isSignedIn: boolean;
  onNavigate: (path: string) => void;
}

export function LandingPage({ isSignedIn, onNavigate }: LandingPageProps) {
  const [stuck, setStuck] = useState(false);
  const [converge, setConverge] = useState(false);

  const landingRef = useRef<HTMLDivElement>(null);
  const heroRef = useRef<HTMLElement>(null);
  const convergenceRef = useRef<HTMLElement>(null);
  const servicesRef = useRef<HTMLElement>(null);
  const finalCtaRef = useRef<HTMLElement>(null);
  const lenisRef = useRef<Lenis | null>(null);
  const stuckRef = useRef(false);
  const heroScrollRef = useRef(0);
  const magneticCtaRef = useRef<HTMLButtonElement>(null);

  const prefersReduced =
    typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // Single unified RAF loop: Lenis smooth scroll on public landing route only
  useEffect(() => {
    const syncStuck = (y: number) => {
      const next = y > 10;
      if (next !== stuckRef.current) {
        stuckRef.current = next;
        setStuck(next);
      }
    };

    if (prefersReduced) {
      const onNativeScroll = () => syncStuck(window.scrollY);
      onNativeScroll();
      window.addEventListener('scroll', onNativeScroll, { passive: true });
      return () => window.removeEventListener('scroll', onNativeScroll);
    }

    const lenis = new Lenis({
      duration: 0.72,
      easing: (t) => 1 - Math.pow(1 - t, 3),
      smoothWheel: true,
      wheelMultiplier: 0.95,
      touchMultiplier: 1.05,
    });
    lenisRef.current = lenis;

    const onLenisScroll = ({ scroll }: { scroll: number }) => {
      syncStuck(scroll);
      ScrollTrigger.update();
    };
    lenis.on('scroll', onLenisScroll);

    const tick = (time: number) => {
      lenis.raf(time * 1000);
    };
    gsap.ticker.add(tick);
    gsap.ticker.lagSmoothing(0);

    return () => {
      lenis.off('scroll', onLenisScroll);
      gsap.ticker.remove(tick);
      lenis.destroy();
      lenisRef.current = null;
    };
  }, [prefersReduced]);

  // Scoped GSAP & ScrollTrigger choreography across all 5 scenes
  useGSAP(
    () => {
      if (prefersReduced || !landingRef.current) return;

      const mm = gsap.matchMedia();

      // Scene 1: Coordinated hero masked headline & supporting copy (overlapping timings, immediately interactive)
      gsap.from('.hero .hero-mask-span', {
        yPercent: 104,
        duration: 0.76,
        stagger: 0.085,
        ease: 'power3.out',
        force3D: true,
        clearProps: 'transform',
      });

      gsap.from('.hero .hero-stagger', {
        y: 14,
        opacity: 0,
        duration: 0.45,
        stagger: 0.06,
        delay: 0.12,
        ease: 'power2.out',
        force3D: true,
        clearProps: 'transform,opacity',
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

      return () => {
        mm.revert();
        ScrollTrigger.getAll().forEach((st) => st.kill());
      };
    },
    { scope: landingRef, dependencies: [prefersReduced] },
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

  const go = (id: string) => {
    const target = document.getElementById(id);
    if (!target) return;
    if (lenisRef.current && !prefersReduced) {
      lenisRef.current.scrollTo(target, { offset: -74, duration: 0.85 });
    } else {
      target.scrollIntoView({ behavior: prefersReduced ? 'auto' : 'smooth' });
    }
  };

  const scrollToTop = () => {
    if (lenisRef.current && !prefersReduced) {
      lenisRef.current.scrollTo(0, { duration: 0.75 });
    } else {
      window.scrollTo({ top: 0, behavior: prefersReduced ? 'auto' : 'smooth' });
    }
  };

  const enter = () => {
    setConverge(true);
    const delay = prefersReduced ? 0 : 320;
    window.setTimeout(() => {
      onNavigate(isSignedIn ? '/app/overview' : '/login');
    }, delay);
  };

  return (
    <div ref={landingRef} className="landing">
      <a className="skip-link" href="#problem">
        Skip to content
      </a>

      <header className={`landing-nav ${stuck ? 'is-stuck' : ''}`}>
        <Logo onClick={scrollToTop} />
        <nav aria-label="Primary sections">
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
            Describe what you want to accomplish. IntentOS computes the shortest valid workflow and makes it happen.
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
              onClick={enter}
            >
              {isSignedIn ? 'Open Workspace' : 'Enter IntentOS'} <ArrowRight size={16} aria-hidden="true" />
            </button>
            <button type="button" className="btn btn-ghost" onClick={() => go('how')}>
              See how it works
            </button>
          </div>
        </div>

        <div className="hero-stage">
          <Suspense fallback={<div className="sculpture-stage" aria-hidden="true" />}>
            <OrbitalSculpture converge={converge} scrollProgressRef={heroScrollRef} />
          </Suspense>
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
                onClick={() => onNavigate(isSignedIn ? '/app/overview' : '/login')}
              >
                {isSignedIn ? 'Open Workspace' : 'Enter IntentOS'} <ArrowRight size={16} aria-hidden="true" />
              </button>
            </div>
          </div>

          {/* Restrained architectural orbital line motif */}
          <svg className="cta-motif" viewBox="0 0 240 240" fill="none" aria-hidden="true">
            <circle cx="120" cy="120" r="88" stroke="#292234" strokeWidth="1" />
            <ellipse cx="120" cy="120" rx="88" ry="34" transform="rotate(-24 120 120)" stroke="#5E4D8A" strokeWidth="1.2" />
            <ellipse cx="120" cy="120" rx="88" ry="34" transform="rotate(28 120 120)" stroke="#B69AF7" strokeOpacity="0.65" strokeWidth="1.2" />
            <circle cx="120" cy="120" r="5" fill="#D8C9FF" />
          </svg>
        </div>
      </section>

      <footer className="site-footer">
        <div>
          <Logo />
          <p className="tagline-foot">Your goals. Not menus.</p>
          <p>
            IntentOS understands objectives, computes the shortest valid workflow, enforces permissions, verifies
            outcomes, and records an auditable trail.
          </p>
        </div>
        <nav aria-label="Footer product links">
          <p className="eyebrow">Product</p>
          <button type="button" onClick={() => go('problem')}>
            Convergence
          </button>
          <button type="button" onClick={() => go('how')}>
            How it works
          </button>
          <button type="button" onClick={() => go('capabilities')}>
            Services &amp; Trust
          </button>
        </nav>
        <nav aria-label="Footer workspace links">
          <p className="eyebrow">Workspace</p>
          <button type="button" onClick={() => onNavigate('/login')}>
            Sign in
          </button>
          <button type="button" onClick={() => onNavigate(isSignedIn ? '/app/overview' : '/login')}>
            Enter IntentOS
          </button>
        </nav>
      </footer>
    </div>
  );
}
