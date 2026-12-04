import { useGSAP } from '@gsap/react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { useRef, useState, type RefObject } from 'react';

gsap.registerPlugin(useGSAP, ScrollTrigger);

interface EngineStage {
  index: string;
  title: string;
  summary: string;
  detail: string;
  technicalNote: string;
  activeNodeIds: string[];
  badge: string;
}

const STAGES: EngineStage[] = [
  {
    index: '01',
    title: 'Understand',
    summary: 'Interpret your request against the current screen, selected item, and workspace rules.',
    detail: 'When a request is unclear or missing limits, IntentOS asks directly instead of guessing.',
    technicalNote: 'Deterministic fast path + schema-constrained interpretation into typed intents.',
    activeNodeIds: ['objective', 'context'],
    badge: 'Intent parsing',
  },
  {
    index: '02',
    title: 'Plan',
    summary: 'Compute the shortest valid workflow across registered application steps.',
    detail: 'Steps already satisfied by where you are working are cleanly bypassed.',
    technicalNote: 'Weighted Dijkstra shortest-path search with backward relevance pruning over finite state facts.',
    activeNodeIds: ['context', 'planner'],
    badge: 'Shortest path',
  },
  {
    index: '03',
    title: 'Authorize',
    summary: 'Authorization is always enforced server-side against your workspace role.',
    detail: 'Only human approval is skipped for permitted read-only actions; writes wait for confirmation.',
    technicalNote: 'Per-request JWT & membership role verification with exact-scope approval hashes.',
    activeNodeIds: ['planner', 'policy'],
    badge: 'Role & approval gate',
  },
  {
    index: '04',
    title: 'Execute',
    summary: 'Apply real application updates — opening views, syncing tables, applying filters, and updating records.',
    detail: 'Changes happen directly through real application controls rather than brittle scripts.',
    technicalNote: 'Allowlisted server handlers paired with typed client UI action dispatch.',
    activeNodeIds: ['policy', 'execute'],
    badge: 'Server + UI dispatch',
  },
  {
    index: '05',
    title: 'Verify',
    summary: 'Check both stored backend data and rendered screen state before marking a task complete.',
    detail: 'Transient errors can retry safely while actions and owners are recorded in Activity.',
    technicalNote: 'Two-layer verification recording server_verified and ui_confirmed audit events.',
    activeNodeIds: ['execute', 'verify'],
    badge: 'Dual verification',
  },
];

interface IntentEngineSceneProps {
  sectionRef?: RefObject<HTMLElement | null>;
  activeStage?: number;
  onStageSelect?: (index: number) => void;
}

export function IntentEngineScene({ sectionRef, activeStage: controlledStage, onStageSelect }: IntentEngineSceneProps) {
  const [localStage, setLocalStage] = useState(0);
  const localRef = useRef<HTMLElement>(null);
  const hostRef = sectionRef ?? localRef;
  const current = controlledStage ?? localStage;
  const stage = STAGES[current] || STAGES[0];
  const isHot = (id: string) => stage.activeNodeIds.includes(id);

  const select = (idx: number) => {
    setLocalStage(idx);
    onStageSelect?.(idx);
  };

  const handleCardPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.pointerType !== 'mouse') return;
    const rect = e.currentTarget.getBoundingClientRect();
    e.currentTarget.style.setProperty('--mx', `${(e.clientX - rect.left).toFixed(1)}px`);
    e.currentTarget.style.setProperty('--my', `${(e.clientY - rect.top).toFixed(1)}px`);
  };

  // Isolate stage scroll updates inside IntentEngineScene so parent LandingPage never re-renders on scroll
  useGSAP(
    () => {
      if (typeof window === 'undefined' || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
      const mm = gsap.matchMedia();
      mm.add('(min-width: 1024px)', () => {
        const root = hostRef.current;
        if (!root) return;
        const stages = gsap.utils.toArray<HTMLElement>('[data-engine-stage]', root);
        stages.forEach((el, idx) => {
          ScrollTrigger.create({
            trigger: el,
            start: 'top 58%',
            end: 'bottom 42%',
            onEnter: () => setLocalStage(idx),
            onEnterBack: () => setLocalStage(idx),
          });
        });
      });
      return () => mm.revert();
    },
    { scope: hostRef },
  );

  return (
    <section ref={hostRef} className="section scene-engine" id="how" aria-labelledby="engine-heading">
      <div className="scene-header-grid">
        <div>
          <p className="eyebrow">02 · The intent engine</p>
          <h2 id="engine-heading" className="masked-heading">
            <span className="mask-clip"><span className="mask-line">Deterministic execution,</span></span>
            <span className="mask-clip"><span className="mask-line">from objective to proof.</span></span>
          </h2>
        </div>
        <div className="scene-header-aside">
          <p className="sub" style={{ margin: 0 }}>
            Authorization is always enforced. Only human approval is skipped for permitted read-only paths.
          </p>
        </div>
      </div>

      <div className="engine-split">
        <div className="engine-chapters" role="list" aria-label="Intent execution stages">
          {STAGES.map((st, idx) => {
            const active = idx === current;
            return (
              <article
                key={st.index}
                role="listitem"
                data-engine-stage={idx}
                className={`engine-chapter ${active ? 'is-active' : ''}`}
              >
                <button
                  type="button"
                  className="engine-chapter-trigger"
                  onClick={() => select(idx)}
                  onMouseEnter={() => select(idx)}
                  onFocus={() => select(idx)}
                  aria-current={active ? 'step' : undefined}
                >
                  <div className="engine-chapter-head">
                    <span className="step-index">{st.index}</span>
                    <h3>{st.title}</h3>
                    <span className="pill">{st.badge}</span>
                  </div>
                  <p className="engine-summary">{st.summary}</p>
                  <p className="engine-detail">{st.detail}</p>
                </button>
              </article>
            );
          })}
        </div>

        <div className="engine-sticky">
          <div className="engine-graph-card spotlight-surface" onPointerMove={handleCardPointerMove}>
            <div className="engine-graph-top">
              <span className="eyebrow">Active stage · {stage.index} {stage.title}</span>
              <span className="pill iris">{stage.badge}</span>
            </div>

            <svg
              className="engine-graph-svg"
              viewBox="0 0 540 420"
              fill="none"
              role="img"
              aria-labelledby="engine-svg-title"
            >
              <title id="engine-svg-title">IntentOS five-stage permissioned execution graph</title>

              <path
                className={`engine-edge ${isHot('objective') && isHot('context') ? 'is-hot' : ''}`}
                d="M 150 66 C 150 100, 270 88, 270 120"
              />
              <path
                className={`engine-edge ${isHot('context') && isHot('planner') ? 'is-hot' : ''}`}
                d="M 270 162 L 270 202"
              />
              <path className="engine-edge is-pruned" d="M 360 225 C 430 225, 452 252, 452 284" strokeDasharray="4 5" />
              <path
                className={`engine-edge ${isHot('planner') && isHot('policy') ? 'is-hot' : ''}`}
                d="M 270 248 C 270 272, 165 266, 165 292"
              />
              <path
                className={`engine-edge ${isHot('policy') && isHot('execute') ? 'is-hot' : ''}`}
                d="M 165 336 C 165 360, 270 342, 270 364"
              />
              <path
                className={`engine-edge ${isHot('execute') && isHot('verify') ? 'is-hot' : ''}`}
                d="M 358 386 L 410 386"
              />

              <g className={`engine-node ${isHot('objective') ? 'is-hot' : ''}`}>
                <rect x="46" y="22" width="208" height="44" rx="10" />
                <text x="64" y="42" className="n-kicker">01 · OBJECTIVE</text>
                <text x="64" y="57" className="n-label">Natural-language intent</text>
              </g>

              <g className={`engine-node ${isHot('context') ? 'is-hot' : ''}`}>
                <rect x="166" y="120" width="208" height="42" rx="10" />
                <text x="184" y="138" className="n-kicker">CONTEXT + CONSTRAINTS</text>
                <text x="184" y="153" className="n-label">View · Record · Role scope</text>
              </g>

              <g className={`engine-node ${isHot('planner') ? 'is-hot' : ''}`}>
                <rect x="166" y="202" width="208" height="46" rx="10" />
                <text x="184" y="221" className="n-kicker">02 · PLANNER</text>
                <text x="184" y="237" className="n-label">Minimum-cost action graph</text>
              </g>

              <g className="engine-node is-pruned">
                <rect x="386" y="284" width="132" height="40" rx="8" />
                <text x="400" y="302" className="n-kicker">BYPASSED STEPS</text>
                <text x="400" y="316" className="n-label">Already satisfied</text>
              </g>

              <g className={`engine-node ${isHot('policy') ? 'is-hot' : ''}`}>
                <rect x="46" y="292" width="238" height="44" rx="10" />
                <text x="64" y="311" className="n-kicker">03 · AUTHORIZATION GATE</text>
                <text x="64" y="326" className="n-label">Always enforced · Writes gated</text>
              </g>

              <g className={`engine-node ${isHot('execute') ? 'is-hot' : ''}`}>
                <rect x="150" y="364" width="208" height="44" rx="10" />
                <text x="168" y="383" className="n-kicker">04 · EXECUTE</text>
                <text x="168" y="398" className="n-label">Server state &amp; UI sync</text>
              </g>

              <g className={`engine-node ${isHot('verify') ? 'is-hot is-mint' : ''}`}>
                <rect x="410" y="364" width="108" height="44" rx="10" />
                <text x="424" y="383" className="n-kicker">05 · VERIFY</text>
                <text x="424" y="398" className="n-label">DB + UI</text>
              </g>
            </svg>

            <div className="engine-graph-foot">
              <span>{stage.detail}</span>
              <details className="engine-tech-disclosure">
                <summary className="mono">Technical detail</summary>
                <p>{stage.technicalNote}</p>
              </details>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
