import { useState, type RefObject } from 'react';

interface EngineStage {
  index: string;
  title: string;
  summary: string;
  detail: string;
  activeNodeIds: string[];
  badge: string;
}

const STAGES: EngineStage[] = [
  {
    index: '01',
    title: 'Understand',
    summary: 'Parse the natural-language objective against your active view, selected entity, and workspace constraints.',
    detail: 'Ambiguous or missing constraints ask for structured clarification rather than guessing.',
    activeNodeIds: ['objective', 'context'],
    badge: 'Intent parsing',
  },
  {
    index: '02',
    title: 'Plan',
    summary: 'Compute the minimum-cost valid sequence across registered application actions using backward relevance pruning.',
    detail: 'Already-satisfied preconditions (such as being on the target record) are skipped cleanly.',
    activeNodeIds: ['context', 'planner'],
    badge: 'Shortest path',
  },
  {
    index: '03',
    title: 'Authorize',
    summary: 'Authorization is always enforced server-side against your workspace role.',
    detail: 'Only human approval is skipped for permitted read-only actions; writes wait for exact-scope confirmation.',
    activeNodeIds: ['planner', 'policy'],
    badge: 'Role & approval gate',
  },
  {
    index: '04',
    title: 'Execute',
    summary: 'Apply real state transitions — routes, direct lookups, synced filters, highlights, and authorized records.',
    detail: 'Each action mutates typed backend and client UI state directly without DOM fragility.',
    activeNodeIds: ['policy', 'execute'],
    badge: 'Server + UI dispatch',
  },
  {
    index: '05',
    title: 'Verify',
    summary: 'Confirm both server data and rendered client UI state independently before marking the workflow complete.',
    detail: 'Transient errors retry safely; every step and actor attribution persists to Activity.',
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
  const current = controlledStage ?? localStage;
  const stage = STAGES[current] || STAGES[0];
  const isHot = (id: string) => stage.activeNodeIds.includes(id);

  const select = (idx: number) => {
    setLocalStage(idx);
    onStageSelect?.(idx);
  };

  return (
    <section ref={sectionRef} className="section scene-engine" id="how" aria-labelledby="engine-heading">
      <div className="scene-header-grid">
        <div>
          <p className="eyebrow">02 · The intent engine</p>
          <h2 id="engine-heading" className="masked-heading">
            <span className="mask-line">Deterministic execution,</span>
            <span className="mask-line">from objective to proof.</span>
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
          <div className="engine-graph-card">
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

              {/* Edges */}
              <path
                className={`engine-edge ${isHot('objective') && isHot('context') ? 'is-hot' : ''}`}
                d="M 150 66 C 150 100, 270 88, 270 120"
              />
              <path
                className={`engine-edge ${isHot('context') && isHot('planner') ? 'is-hot' : ''}`}
                d="M 270 162 L 270 202"
              />
              {/* Side eliminated branch */}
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

              {/* Node 01: Objective */}
              <g className={`engine-node ${isHot('objective') ? 'is-hot' : ''}`}>
                <rect x="46" y="22" width="208" height="44" rx="10" />
                <text x="64" y="42" className="n-kicker">01 · OBJECTIVE</text>
                <text x="64" y="57" className="n-label">Natural-language intent</text>
              </g>

              {/* Node 01b: Context */}
              <g className={`engine-node ${isHot('context') ? 'is-hot' : ''}`}>
                <rect x="166" y="120" width="208" height="42" rx="10" />
                <text x="184" y="138" className="n-kicker">CONTEXT + CONSTRAINTS</text>
                <text x="184" y="153" className="n-label">View · Record · Role scope</text>
              </g>

              {/* Node 02: Dijkstra Planner */}
              <g className={`engine-node ${isHot('planner') ? 'is-hot' : ''}`}>
                <rect x="166" y="202" width="208" height="46" rx="10" />
                <text x="184" y="221" className="n-kicker">02 · DIJKSTRA PLANNER</text>
                <text x="184" y="237" className="n-label">Minimum-cost action graph</text>
              </g>

              {/* Pruned branch callout */}
              <g className="engine-node is-pruned">
                <rect x="386" y="284" width="132" height="40" rx="8" />
                <text x="400" y="302" className="n-kicker">PRUNED STEPS</text>
                <text x="400" y="316" className="n-label">Skipped by context</text>
              </g>

              {/* Node 03: Policy & Permission */}
              <g className={`engine-node ${isHot('policy') ? 'is-hot' : ''}`}>
                <rect x="46" y="292" width="238" height="44" rx="10" />
                <text x="64" y="311" className="n-kicker">03 · AUTHORIZATION GATE</text>
                <text x="64" y="326" className="n-label">Always enforced · Writes gated</text>
              </g>

              {/* Node 04: Execute */}
              <g className={`engine-node ${isHot('execute') ? 'is-hot' : ''}`}>
                <rect x="150" y="364" width="208" height="44" rx="10" />
                <text x="168" y="383" className="n-kicker">04 · EXECUTE</text>
                <text x="168" y="398" className="n-label">Server state &amp; UI sync</text>
              </g>

              {/* Node 05: Verify */}
              <g className={`engine-node ${isHot('verify') ? 'is-hot is-mint' : ''}`}>
                <rect x="410" y="364" width="108" height="44" rx="10" />
                <text x="424" y="383" className="n-kicker">05 · VERIFY</text>
                <text x="424" y="398" className="n-label">DB + DOM</text>
              </g>
            </svg>

            <div className="engine-graph-foot">
              <span>{stage.detail}</span>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
