import type { RefObject } from 'react';

interface ConvergenceSceneProps {
  sectionRef?: RefObject<HTMLElement | null>;
}

const GHOST_HOPS_TOP = ['Menu', 'Payments', 'Page 1..4', 'Filter', 'Record', 'Ticket'] as const;
const GHOST_HOPS_BOTTOM = ['Sidebar', 'Reports', 'Dates', 'Export CSV'] as const;

export function ConvergenceScene({ sectionRef }: ConvergenceSceneProps) {
  return (
    <section ref={sectionRef} className="section scene-convergence" id="problem" aria-labelledby="convergence-heading">
      <div className="scene-header-grid">
        <div>
          <p className="eyebrow">01 · Navigation convergence</p>
          <h2 id="convergence-heading" className="masked-heading">
            <span className="mask-line">The web makes you</span>
            <span className="mask-line">find your way.</span>
          </h2>
        </div>
        <div className="scene-header-aside">
          <p className="sub" style={{ margin: 0 }}>
            Traditional interfaces scatter simple objectives across menus, pages, filters, and drawers. IntentOS computes
            and verifies the shortest valid route in one pass.
          </p>
          <span className="viz-tag mono">Conceptual navigation topology</span>
        </div>
      </div>

      <div className="convergence-frame">
        <div className="convergence-svg-wrap">
          <svg
            className="convergence-svg"
            viewBox="0 0 960 320"
            fill="none"
            role="img"
            aria-labelledby="conv-svg-title conv-svg-desc"
          >
            <title id="conv-svg-title">Navigation convergence from multi-hop paths to one optimized route</title>
            <desc id="conv-svg-desc">
              Illustrates three branching manual UI paths with intermediate steps converging into one permission-validated
              shortest route leading to a verified outcome.
            </desc>

            <defs>
              <linearGradient id="convSpineGrad" gradientUnits="userSpaceOnUse" x1="76" y1="164" x2="838" y2="164">
                <stop offset="0%" stopColor="#9C7EF5" />
                <stop offset="68%" stopColor="#D8C9FF" />
                <stop offset="100%" stopColor="#3DDC97" />
              </linearGradient>
            </defs>

            {/* Subtle architectural coordinate hairlines */}
            <line x1="36" y1="54" x2="924" y2="54" stroke="#221B30" strokeDasharray="3 5" strokeWidth="1" />
            <line x1="36" y1="164" x2="924" y2="164" stroke="#292234" strokeWidth="1" />
            <line x1="36" y1="268" x2="924" y2="268" stroke="#221B30" strokeDasharray="3 5" strokeWidth="1" />

            {/* Multi-hop ghost branches */}
            <path
              className="conv-ghost-path"
              d="M 76 164 C 146 164, 152 54, 232 54 L 636 54 C 722 54, 756 164, 838 164"
              stroke="#453C57"
              strokeWidth="1.5"
              strokeDasharray="6 6"
            />
            <path
              className="conv-ghost-path"
              d="M 76 164 C 168 164, 184 108, 280 108 L 570 108 C 674 108, 728 164, 838 164"
              stroke="#3A324B"
              strokeWidth="1.3"
              strokeDasharray="4 6"
            />
            <path
              className="conv-ghost-path"
              d="M 76 164 C 154 164, 168 268, 256 268 L 604 268 C 700 268, 742 164, 838 164"
              stroke="#453C57"
              strokeWidth="1.5"
              strokeDasharray="6 6"
            />

            {/* Primary shortest valid route */}
            <path
              className="conv-valid-path"
              d="M 76 164 L 838 164"
              stroke="url(#convSpineGrad)"
              strokeWidth="2.8"
              strokeLinecap="round"
            />

            {/* Ghost intermediate waypoints — Upper manual route */}
            {GHOST_HOPS_TOP.map((hop, idx) => {
              const x = 226 + idx * 82;
              return (
                <g key={hop} className="conv-node conv-ghost-node">
                  <circle cx={x} cy={54} r="4.5" fill="#1B1525" stroke="#5A4E70" strokeWidth="1.2" />
                  <text x={x} y={36} textAnchor="middle" fill="#8C82A0" fontSize="10.5" fontFamily="var(--mono)">
                    {hop}
                  </text>
                </g>
              );
            })}

            {/* Ghost mid route label */}
            <g className="conv-node conv-ghost-node">
              <circle cx="425" cy="108" r="4" fill="#1B1525" stroke="#514665" strokeWidth="1.2" />
              <text x="425" y="94" textAnchor="middle" fill="#776D8A" fontSize="10" fontFamily="var(--mono)">
                Manual search · Modal · Pagination · Confirm
              </text>
            </g>

            {/* Ghost lower route */}
            {GHOST_HOPS_BOTTOM.map((hop, idx) => {
              const x = 266 + idx * 112;
              return (
                <g key={hop} className="conv-node conv-ghost-node">
                  <circle cx={x} cy={268} r="4.5" fill="#1B1525" stroke="#5A4E70" strokeWidth="1.2" />
                  <text x={x} y={292} textAnchor="middle" fill="#8C82A0" fontSize="10.5" fontFamily="var(--mono)">
                    {hop}
                  </text>
                </g>
              );
            })}

            {/* Origin Node */}
            <g className="conv-node">
              <circle cx="76" cy="164" r="14" fill="#1B1525" stroke="#B69AF7" strokeWidth="2" />
              <circle cx="76" cy="164" r="4.5" fill="#F0EDF5" />
              <text x="76" y="198" textAnchor="middle" fill="#F0EDF5" fontSize="11.5" fontWeight="600">
                Objective
              </text>
            </g>

            {/* Optimized Route Milestones */}
            <g className="conv-node conv-spine-node">
              <rect x="266" y="146" width="144" height="36" rx="18" fill="#171225" stroke="#584780" strokeWidth="1.2" />
              <text x="338" y="168" textAnchor="middle" fill="#D8C9FF" fontSize="11" fontFamily="var(--mono)">
                01 · Authorize
              </text>
            </g>

            <g className="conv-node conv-spine-node">
              <rect x="488" y="146" width="166" height="36" rx="18" fill="#171225" stroke="#6E57A6" strokeWidth="1.4" />
              <text x="571" y="168" textAnchor="middle" fill="#F0EDF5" fontSize="11" fontFamily="var(--mono)">
                02 · Shortest Plan
              </text>
            </g>

            {/* Verified Destination Hub */}
            <g className="conv-node conv-dest-node">
              <circle className="conv-dest-ring" cx="838" cy="164" r="26" stroke="#3DDC97" strokeOpacity="0.35" strokeWidth="1.5" />
              <circle cx="838" cy="164" r="16" fill="#10251C" stroke="#3DDC97" strokeWidth="2" />
              <path d="M 831 164.5 L 836 169.5 L 846 158.5" stroke="#3DDC97" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
              <text x="838" y="206" textAnchor="middle" fill="#3DDC97" fontSize="12" fontWeight="600">
                Verified outcome
              </text>
            </g>
          </svg>
        </div>

        <div className="convergence-legend">
          <div>
            <span className="legend-swatch ghost" />
            <span>Eliminated multi-hop detours (redundant menus, manual pagination, wrong service routes)</span>
          </div>
          <div>
            <span className="legend-swatch valid" />
            <span>Shortest permissioned path selected by IntentOS planner and verified in state + UI</span>
          </div>
        </div>
      </div>
    </section>
  );
}
