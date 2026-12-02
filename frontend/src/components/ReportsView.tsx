import { useState } from 'react';

import { api } from '../api';
import type { MonthlyReport } from '../types';

interface ReportsViewProps {
  report: MonthlyReport | null;
  dateFrom: string;
  dateTo: string;
  onReportUpdated: (report: MonthlyReport, from: string, to: string) => void;
}

function formatInr(minor: number, currency = 'INR'): string {
  return `${currency} ${(minor / 100).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
}

export function ReportsView({ report, dateFrom, dateTo, onReportUpdated }: ReportsViewProps) {
  const [fromInput, setFromInput] = useState(dateFrom ? dateFrom.slice(0, 10) : '');
  const [toInput, setToInput] = useState(dateTo ? dateTo.slice(0, 10) : '');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleGenerate(usePrevMonth = false) {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getMonthlyReport(
        usePrevMonth || !fromInput || !toInput
          ? undefined
          : { from: `${fromInput}T00:00:00+00:00`, to: `${toInput}T00:00:00+00:00` },
      );
      setFromInput(res.date_from.slice(0, 10));
      setToInput(res.date_to.slice(0, 10));
      onReportUpdated(res, res.date_from, res.date_to);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to generate report.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="canvas-stack" data-testid="reports-view">
      <section className="panel compact-panel">
        <div className="panel-head">
          <div>
            <p className="eyebrow">REPORTS &amp; ANALYTICS</p>
            <h2>Payment Operations Report</h2>
          </div>
          {report && (
            <button
              type="button"
              className="btn-primary"
              onClick={() => void api.downloadMonthlyCsv({ from: report.date_from, to: report.date_to })}
            >
              Download CSV
            </button>
          )}
        </div>

        <div className="toolbar">
          <div className="action-bar" style={{ marginTop: 0 }}>
            <input
              type="date"
              className="input"
              style={{ maxWidth: 170 }}
              value={fromInput}
              onChange={(e) => setFromInput(e.target.value)}
              aria-label="Report start date (inclusive)"
            />
            <input
              type="date"
              className="input"
              style={{ maxWidth: 170 }}
              value={toInput}
              onChange={(e) => setToInput(e.target.value)}
              aria-label="Report end date (exclusive)"
            />
            <button type="button" className="btn-secondary" onClick={() => void handleGenerate(false)} disabled={loading}>
              {loading ? 'Generating…' : 'Apply Range'}
            </button>
            <button type="button" className="btn-secondary" onClick={() => void handleGenerate(true)} disabled={loading}>
              Previous Calendar Month
            </button>
          </div>
        </div>

        {error && (
          <div className="alert-banner danger" role="alert">
            {error}
          </div>
        )}

        {!report ? (
          <p className="muted-copy">Select a date range or click Previous Calendar Month to generate a report.</p>
        ) : (
          <div className="detail-stack" style={{ marginTop: 14 }}>
            <p className="muted-sub">
              Period: <strong className="mono">{report.period_label}</strong> (inclusive start{' '}
              <code className="mono">{report.date_from.slice(0, 10)}</code>, exclusive end{' '}
              <code className="mono">{report.date_to.slice(0, 10)}</code>)
            </p>

            <section className="metrics-grid">
              <div className="metric-card">
                <span className="eyebrow">TRANSACTIONS</span>
                <strong className="metric-val">{report.total_transactions}</strong>
                <span className="muted-sub">Matched in period</span>
              </div>
              <div className="metric-card">
                <span className="eyebrow">SUCCESSFUL REVENUE</span>
                <strong className="metric-val" style={{ color: 'var(--success)' }}>
                  {formatInr(report.succeeded_amount_minor, report.currency)}
                </strong>
                <span className="muted-sub">Settled payments</span>
              </div>
              <div className="metric-card">
                <span className="eyebrow">FAILED VOLUME</span>
                <strong className="metric-val danger-text">
                  {formatInr(report.failed_amount_minor, report.currency)}
                </strong>
                <span className="muted-sub">Failed attempts</span>
              </div>
              <div className="metric-card">
                <span className="eyebrow">TOTAL ATTEMPTED</span>
                <strong className="metric-val">{formatInr(report.total_amount_minor, report.currency)}</strong>
                <span className="muted-sub">All statuses combined</span>
              </div>
            </section>

            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Dimension</th>
                    <th>Key</th>
                    <th>Count</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(report.status_breakdown).map(([k, v]) => (
                    <tr key={`st-${k}`}>
                      <td>Payment Status</td>
                      <td className="mono">{k}</td>
                      <td className="mono">{v}</td>
                    </tr>
                  ))}
                  {Object.entries(report.failure_codes).map(([k, v]) => (
                    <tr key={`fc-${k}`}>
                      <td>Failure Reason</td>
                      <td className="mono">{k}</td>
                      <td className="mono">{v}</td>
                    </tr>
                  ))}
                  {report.total_transactions === 0 && (
                    <tr>
                      <td colSpan={3} className="empty-cell">
                        No transactions found in this date range.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
