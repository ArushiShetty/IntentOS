import { useEffect, useState } from 'react';
import { Download } from 'lucide-react';

import { api } from '../api';
import { humanFailureReason } from '../lib/status';
import type { MonthlyReport } from '../types';

interface ReportsViewProps {
  report: MonthlyReport | null;
  dateFrom: string;
  dateTo: string;
  onReportUpdated: (report: MonthlyReport, from: string, to: string) => void;
  onDrillDownFailure?: (failureCode: string, fromIso: string, toIso: string) => void;
}

function formatInr(minor: number, currency = 'INR'): string {
  return `${currency === 'INR' ? '₹' : `${currency} `}${(minor / 100).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
}

/** Convert exclusive UTC end timestamp (e.g. 2026-12-01T00:00:00Z) to inclusive calendar date YYYY-MM-DD (2026-11-30). */
function exclusiveToInclusiveDate(iso: string): string {
  if (!iso) return '';
  const datePart = iso.slice(0, 10);
  const dt = new Date(`${datePart}T00:00:00Z`);
  if (Number.isNaN(dt.getTime())) return datePart;
  dt.setUTCDate(dt.getUTCDate() - 1);
  return dt.toISOString().slice(0, 10);
}

/** Convert inclusive user calendar date (2026-11-30) to exclusive UTC ISO bound (2026-12-01T00:00:00+00:00). */
function inclusiveToExclusiveIso(dateStr: string): string {
  const dt = new Date(`${dateStr}T00:00:00Z`);
  if (Number.isNaN(dt.getTime())) return `${dateStr}T00:00:00+00:00`;
  dt.setUTCDate(dt.getUTCDate() + 1);
  return `${dt.toISOString().slice(0, 10)}T00:00:00+00:00`;
}

export function ReportsView({ report, dateFrom, dateTo, onReportUpdated, onDrillDownFailure }: ReportsViewProps) {
  const [fromInput, setFromInput] = useState(dateFrom ? dateFrom.slice(0, 10) : '');
  const [toInput, setToInput] = useState(dateTo ? exclusiveToInclusiveDate(dateTo) : '');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const srcFrom = report?.date_from || dateFrom;
    const srcTo = report?.date_to || dateTo;
    if (srcFrom) setFromInput(srcFrom.slice(0, 10));
    if (srcTo) setToInput(exclusiveToInclusiveDate(srcTo));
  }, [report?.date_from, report?.date_to, dateFrom, dateTo]);

  async function handleGenerate(usePrevMonth = false) {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getMonthlyReport(
        usePrevMonth || !fromInput || !toInput
          ? undefined
          : { from: `${fromInput}T00:00:00+00:00`, to: inclusiveToExclusiveIso(toInput) },
      );
      setFromInput(res.date_from.slice(0, 10));
      setToInput(exclusiveToInclusiveDate(res.date_to));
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
            ? { from: `${fromInput}T00:00:00+00:00`, to: inclusiveToExclusiveIso(toInput) }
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
        <p>Aggregated metrics and matching CSV export for the selected calendar period (UTC).</p>
      </div>

      <div className="toolbar">
        <input
          type="date"
          value={fromInput}
          onChange={(e) => setFromInput(e.target.value)}
          aria-label="Report start date"
        />
        <input
          type="date"
          value={toInput}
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
          <Download size={14} /> Export CSV {report ? `(${report.total_transactions})` : ''}
        </button>
      </div>

      {error && (
        <div className="form-error" role="alert" style={{ marginBottom: 12 }}>
          {error}
        </div>
      )}

      {!report ? (
        <div className="empty">Select “Previous calendar month” or submit a reporting objective to load report metrics.</div>
      ) : (
        <div data-testid="report-summary-panel">
          <div className="metrics">
            <div className="metric">
              <span>Settled revenue (INR)</span>
              <b>{formatInr(report.succeeded_amount_minor, report.currency)}</b>
            </div>
            <div className="metric">
              <span>Failed volume (INR)</span>
              <b>{formatInr(report.failed_amount_minor, report.currency)}</b>
            </div>
            <div className="metric">
              <span>Attempted volume (INR)</span>
              <b>{formatInr(report.total_amount_minor, report.currency)}</b>
            </div>
            <div className="metric">
              <span>Transactions (CSV matches all)</span>
              <b>{report.total_transactions.toLocaleString('en-IN')}</b>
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
              <span>Failure reasons {onDrillDownFailure ? '· click to inspect' : ''}</span>
              {failureEntries.length === 0 ? (
                <p className="muted">No failures in this period.</p>
              ) : (
                failureEntries.map(([code, count]) => (
                  <button
                    type="button"
                    className="bar-row"
                    key={code}
                    style={{ width: '100%', textAlign: 'left', padding: '4px 0' }}
                    onClick={() => onDrillDownFailure?.(code, report.date_from, report.date_to)}
                    title={`Inspect ${humanFailureReason(code)} payments in this range`}
                  >
                    <span>{humanFailureReason(code)}</span>
                    <i style={{ width: `${(count / maxFail) * 100}%` }} />
                    <b>{count}</b>
                  </button>
                ))
              )}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
