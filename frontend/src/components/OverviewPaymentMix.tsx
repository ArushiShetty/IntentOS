import { useState } from 'react';
import type { OverviewMetrics } from '../types';

const STATUS = [
  { id: 'succeeded', label: 'Succeeded', color: 'var(--success)' },
  { id: 'failed', label: 'Failed', color: 'var(--fail)' },
  { id: 'pending', label: 'Pending', color: 'var(--approval)' },
] as const;

export function OverviewPaymentMix({ overview }: { overview: OverviewMetrics | null }) {
  const [selected, setSelected] = useState<(typeof STATUS)[number]['id']>('succeeded');
  const total = overview?.total_transactions ?? 0;
  const counts = {
    succeeded: overview?.succeeded_transactions ?? 0,
    failed: overview?.failed_transactions ?? 0,
    pending: Math.max(0, total - (overview?.succeeded_transactions ?? 0) - (overview?.failed_transactions ?? 0)),
  };
  const shares = STATUS.map(({ id }) => total ? (counts[id] / total) * 100 : 0);
  const active = STATUS.find(({ id }) => id === selected) ?? STATUS[0];
  let offset = 0;
  const segments = STATUS.map(({ color }, index) => {
    const start = offset;
    offset += shares[index];
    return { color, start, end: offset };
  });
  const stops = segments
    .filter(({ start, end }) => end > start)
    .map(({ color, start, end }) => 'color-mix(in srgb, ' + color + ' 48%, var(--surface)) ' + start + '% ' + end + '%');

  return (
    <section className="overview-health" aria-labelledby="overview-health-title">
      <header className="overview-panel-header">
        <h2 id="overview-health-title">Payment status</h2>
      </header>
      {total > 0 ? (
        <div className="overview-payment-mix">
          <div
            className="overview-payment-ring"
            style={{ backgroundImage: 'conic-gradient(from -90deg, ' + stops.join(', ') + ')' }}
            aria-hidden="true"
          >
            {segments.map(({ color, start, end }, index) => end > start && (
              <i
                key={STATUS[index].id}
                className="overview-payment-highlight"
                data-selected={STATUS[index].id === selected}
                style={{ backgroundImage: 'conic-gradient(from -90deg, transparent ' + start + '%, ' + color + ' ' + start + '% ' + end + '%, transparent ' + end + '%)' }}
              />
            ))}
            <div className="overview-payment-center">
              <strong>{(counts[selected] / total).toLocaleString('en-IN', { style: 'percent', maximumFractionDigits: 1 })}</strong>
              <span>{active.label}</span>
            </div>
          </div>
          <div className="overview-payment-legend" role="group" aria-label="Explore payment statuses">
            {STATUS.map(({ id, label, color }) => (
              <button
                key={id}
                type="button"
                aria-pressed={selected === id}
                onClick={() => setSelected(id)}
              >
                <i style={{ backgroundColor: color }} aria-hidden="true" />
                <span>{label}</span>
                <strong>{counts[id].toLocaleString('en-IN')}</strong>
              </button>
            ))}
          </div>
          <p className="sr-only" role="status">
            {active.label}: {counts[selected].toLocaleString('en-IN')} of {total.toLocaleString('en-IN')} payments.
          </p>
        </div>
      ) : (
        <p className="overview-panel-empty">
          {overview ? 'No payments in this period.' : 'Waiting for payment data.'}
        </p>
      )}
    </section>
  );
}
