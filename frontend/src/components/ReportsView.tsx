import { useState } from 'react';
import { Download } from 'lucide-react';

import { api } from '../api';
import { humanFailureReason } from '../lib/status';
import type { MonthlyReport } from '../types';

interface ReportsViewProps {
  report: MonthlyReport | null;
  dateFrom: string;
  dateTo: string;
  onReportUpdated: (report: MonthlyReport, from: string, to: string) => void;
}

function formatInr(minor: number, currency = 'INR'): string {
  return `${currency === 'INR' ? '₹' : `${currency} `}${(minor / 100).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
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
      setError(err instanceof Error ? err.message : 'Unable to generate report.');
    } finally {
      setLoading(false);
    }
  }

  async function handleExportCsv() {
    setError(null);
    try {
      const params =
        report?.date_from && report?.date_to
          ? { from: report.date_from, to: report.date_to }
          : fromInput && toInput
            ? { from: `${fromInput}T00:00:00+00:00`, to: `${toInput}T00:00:00+00:00` }
            : undefined;
      await api.downloadMonthlyCsv(params);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to export CSV.');
    }
  }

  const statusEntries = Object.entries(report?.status_breakdown || {});
  const failureEntries = Object.entries(report?.failure_codes || {});
  const maxStatus = Math.max(1, ...statusEntries.map(([, v]) => v));
  const maxFail = Math.max(1, ...failureEntries.map(([, v]) => v));

  return (
    <>
      <div className="page-head">
        <p className="eyebrow">Reports</p>
        <h1>{report?.period_label || 'Monthly Operations Report'}</h1>
        <p>Authorized database-side aggregates for the selected calendar period and matching CSV export.</p>
      </div>

      <div className="toolbar">
        <input
          type="date"
          value={fromInput || (report?.date_from ? report.date_from.slice(0, 10) : '')}
          onChange={(e) => setFromInput(e.target.value)}
          aria-label="Report start date"
        />
        <input
          type="date"
          value={toInput || (report?.date_to ? report.date_to.slice(0, 10) : '')}
          onChange={(e) => setToInput(e.target.value)}
          aria-label="Report end date"
        />
        <button type="button" className="btn btn-primary" disabled={loading} onClick={() => handleGenerate(true)}>
          {loading ? 'Loading…' : 'Previous calendar month'}
        </button>
        {fromInput && toInput && (
          <button type="button" className="btn btn-ghost" disabled={loading} onClick={() => handleGenerate(false)}>
            Apply range
          </button>
        )}
        <button type="button" className="btn btn-ghost" onClick={handleExportCsv} data-testid="export-csv-btn">
          <Download size={14} /> Export CSV
        </button>
      </div>

      {error && (
        <div className="form-error" role="alert" style={{ marginBottom: 12 }}>
          {error}
        </div>
      )}

      {!report ? (
        <div className="empty">Select “Previous calendar month” or submit a reporting objective to load authorized aggregates.</div>
      ) : (
        <div data-testid="report-summary-panel">
          <div className="metrics">
            <div className="metric">
              <span>Settled revenue</span>
              <b>{formatInr(report.succeeded_amount_minor, report.currency)}</b>
            </div>
            <div className="metric">
              <span>Failed volume</span>
              <b>{formatInr(report.failed_amount_minor, report.currency)}</b>
            </div>
            <div className="metric">
              <span>Attempted volume</span>
              <b>{formatInr(report.total_amount_minor, report.currency)}</b>
            </div>
            <div className="metric">
              <span>Transactions</span>
              <b>{report.total_transactions}</b>
            </div>
          </div>

          {report.total_transactions === 0 && (
            <div className="empty" style={{ marginTop: 14 }}>
              No authorized payment activity in this period.
            </div>
          )}

          <div className="charts">
            <div className="metric">
              <span>Status distribution</span>
              {statusEntries.length === 0 ? (
                <p className="muted">No records in range.</p>
              ) : (
                statusEntries.map(([st, count]) => (
                  <div className="bar-row" key={st}>
                    <span>{st}</span>
                    <i
                      style={{
                        width: `${(count / maxStatus) * 100}%`,
                        background:
                          st === 'succeeded' ? 'var(--success)' : st === 'failed' ? 'var(--fail)' : 'var(--approval)',
                      }}
                    />
                    <b>{count}</b>
                  </div>
                ))
              )}
            </div>

            <div className="metric">
              <span>Failure reasons</span>
              {failureEntries.length === 0 ? (
                <p className="muted">No failures in this period.</p>
              ) : (
                failureEntries.map(([code, count]) => (
                  <div className="bar-row" key={code}>
                    <span title={code}>{humanFailureReason(code)}</span>
                    <i style={{ width: `${(count / maxFail) * 100}%` }} />
                    <b>{count}</b>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
