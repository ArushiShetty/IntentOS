import { useState, type RefObject } from 'react';
import {
  Activity,
  CheckCircle2,
  FileBarChart,
  History,
  LockKeyhole,
  Package,
  ShieldCheck,
  Ticket,
  Wallet,
} from 'lucide-react';

interface ConnectedServiceItem {
  id: 'products' | 'payments' | 'support' | 'reports' | 'activity';
  name: string;
  route: string;
  summary: string;
  actions: string;
  x: number;
  y: number;
  icon: typeof Package;
}

const SERVICES: ConnectedServiceItem[] = [
  {
    id: 'products',
    name: 'Products',
    route: '/app/products',
    summary: 'Catalogue search, INR budget constraints, and side-by-side 2–3 product comparison.',
    actions: 'search_products · compare_products · OPEN_PRODUCTS · HIGHLIGHT_PRODUCTS',
    x: 108,
    y: 78,
    icon: Package,
  },
  {
    id: 'payments',
    name: 'Payments',
    route: '/app/transactions',
    summary: 'Authorized direct transaction lookup, failure diagnosis, exact-row table synchronization, and ticket linking.',
    actions: 'get_transaction_by_reference · filter_payments · SELECT_TRANSACTION',
    x: 532,
    y: 78,
    icon: Wallet,
  },
  {
    id: 'support',
    name: 'Support',
    route: '/app/tickets',
    summary: 'Approval-gated single or batch ticket creation, duplicate prevention, queue filters, and resolution.',
    actions: 'create_ticket · batch_create_tickets · resolve_ticket · SELECT_TICKET',
    x: 92,
    y: 266,
    icon: Ticket,
  },
  {
    id: 'reports',
    name: 'Reports',
    route: '/app/reports',
    summary: 'Calendar-month operational aggregates, interactive failure drilldown, and full batch CSV export.',
    actions: 'generate_monthly_report · OPEN_REPORTS · SET_REPORT_PERIOD',
    x: 548,
    y: 266,
    icon: FileBarChart,
  },
  {
    id: 'activity',
    name: 'Activity',
    route: '/app/history',
    summary: 'RBAC-scoped workflow audit trail with server-side filters, actor attribution, and execution timelines.',
    actions: 'fetch_activity_runs · OPEN_ACTIVITY · SET_ACTIVITY_FILTERS',
    x: 320,
    y: 332,
    icon: Activity,
  },
];

const CENTER_X = 320;
const CENTER_Y = 178;

interface ServicesMapSceneProps {
  sectionRef?: RefObject<HTMLElement | null>;
}

export function ServicesMapScene({ sectionRef }: ServicesMapSceneProps) {
  const [selectedId, setSelectedId] = useState<ConnectedServiceItem['id']>('payments');
  const activeService = SERVICES.find((s) => s.id === selectedId) || SERVICES[1];
  const ActiveIcon = activeService.icon;

  const handleDetailPointerMove = (e: React.PointerEvent<HTMLElement>) => {
    if (e.pointerType !== 'mouse') return;
    const rect = e.currentTarget.getBoundingClientRect();
    e.currentTarget.style.setProperty('--mx', `${(e.clientX - rect.left).toFixed(1)}px`);
    e.currentTarget.style.setProperty('--my', `${(e.clientY - rect.top).toFixed(1)}px`);
  };

  return (
    <section
      ref={sectionRef}
      className="section scene-services"
      id="capabilities"
      aria-labelledby="services-heading"
    >
      <div className="scene-header-grid">
        <div>
          <p className="eyebrow">03 · Connected workspace services</p>
          <h2 id="services-heading" className="masked-heading">
            <span className="mask-line">Five services,</span>
            <span className="mask-line">one action contract.</span>
          </h2>
        </div>
        <div className="scene-header-aside">
          <p className="sub" style={{ margin: 0 }}>
            Products, Payments, Support, Reports, and Activity share the same Dijkstra planner, permission boundary,
            and verification layer.
          </p>
        </div>
      </div>

      <div className="service-map-layout">
        <div className="service-map-stage">
          <svg className="service-map-svg" viewBox="0 0 640 380" fill="none" aria-hidden="true">
            <circle cx={CENTER_X} cy={CENTER_Y} r="154" stroke="#1E182B" strokeWidth="1" />
            <circle cx={CENTER_X} cy={CENTER_Y} r="136" stroke="#261F36" strokeDasharray="3 6" />
            <circle cx={CENTER_X} cy={CENTER_Y} r="84" stroke="#2D2340" />
            <line x1={CENTER_X} y1="18" x2={CENTER_X} y2="362" stroke="#1A1525" strokeWidth="1" />
            <line x1="36" y1={CENTER_Y} x2="604" y2={CENTER_Y} stroke="#1A1525" strokeWidth="1" />
            {SERVICES.map((svc, idx) => {
              const active = svc.id === activeService.id;
              const dx = svc.x - CENTER_X;
              const dy = svc.y - CENTER_Y;
              const sweep = idx % 2 === 0 ? 1 : -1;
              const cx1 = CENTER_X + dx * 0.34 - dy * 0.22 * sweep;
              const cy1 = CENTER_Y + dy * 0.34 + dx * 0.16 * sweep;
              const cx2 = CENTER_X + dx * 0.72 + dy * 0.12 * sweep;
              const cy2 = CENTER_Y + dy * 0.72 - dx * 0.1 * sweep;
              return (
                <path
                  key={svc.id}
                  d={`M ${CENTER_X} ${CENTER_Y} C ${cx1.toFixed(1)} ${cy1.toFixed(1)}, ${cx2.toFixed(1)} ${cy2.toFixed(1)}, ${svc.x} ${svc.y}`}
                  className={`service-tether ${active ? 'is-hot' : ''}`}
                />
              );
            })}
          </svg>

          {/* Central Hub Node */}
          <div
            className="map-hub-node"
            style={{
              left: `${(CENTER_X / 640) * 100}%`,
              top: `${(CENTER_Y / 380) * 100}%`,
            }}
          >
            <span className="eyebrow">Core</span>
            <strong>IntentOS Engine</strong>
            <small>Planner · RBAC · Audit</small>
          </div>

          {/* 5 Interactive Service Nodes */}
          {SERVICES.map((svc) => {
            const Icon = svc.icon;
            const active = svc.id === activeService.id;
            return (
              <button
                key={svc.id}
                type="button"
                className={`map-service-node ${active ? 'is-selected' : ''}`}
                style={{
                  left: `${(svc.x / 640) * 100}%`,
                  top: `${(svc.y / 380) * 100}%`,
                }}
                onMouseEnter={() => setSelectedId(svc.id)}
                onFocus={() => setSelectedId(svc.id)}
                onClick={() => setSelectedId(svc.id)}
                aria-pressed={active}
              >
                <Icon size={15} aria-hidden="true" />
                <span>{svc.name}</span>
              </button>
            );
          })}
        </div>

        <aside className="service-map-detail spotlight-surface" aria-live="polite" onPointerMove={handleDetailPointerMove}>
          <div className="service-detail-head">
            <span className="pill iris">
              <ActiveIcon size={13} aria-hidden="true" /> {activeService.name}
            </span>
            <span className="pill mint" style={{ fontSize: 10 }}>Implemented</span>
          </div>
          <h3>{activeService.name} Adapter</h3>
          <p>{activeService.summary}</p>
          <div className="service-detail-actions">
            <span className="eyebrow">Registered actions · {activeService.route}</span>
            <code className="mono">{activeService.actions}</code>
          </div>
          <div className="service-selector-pills" role="group" aria-label="Select service details">
            {SERVICES.map((svc) => (
              <button
                key={svc.id}
                type="button"
                className={`context-chip ${svc.id === activeService.id ? 'is-active' : ''}`}
                onClick={() => setSelectedId(svc.id)}
              >
                {svc.name}
              </button>
            ))}
          </div>
        </aside>
      </div>

      <div className="trust" style={{ marginTop: 40 }}>
        <article>
          <LockKeyhole size={16} aria-hidden="true" />
          <h3>Permission-aware</h3>
          <p>Every action is validated server-side against your authenticated workspace role.</p>
        </article>
        <article>
          <ShieldCheck size={16} aria-hidden="true" />
          <h3>Exact-scope approval</h3>
          <p>Writes present exact target records and counts for review before execution.</p>
        </article>
        <article>
          <CheckCircle2 size={16} aria-hidden="true" />
          <h3>Verified outcomes</h3>
          <p>Server data and client UI state are checked independently before finishing.</p>
        </article>
        <article>
          <History size={16} aria-hidden="true" />
          <h3>Safe recovery &amp; audit</h3>
          <p>Transient interruptions retry safely while objectives and actors persist in Activity.</p>
        </article>
      </div>
    </section>
  );
}
