import { useEffect, useState } from 'react';
import { ArrowUpRight, Download } from 'lucide-react';

import { api } from '../api';
import { humanFailureReason } from '../lib/status';
import type { MonthlyReport } from '../types';

interface ReportsViewProps {
  report: MonthlyReport | null;
  dateFrom: string;
  dateTo: string;
  onReportUpdated: (report: MonthlyReport, from: string, to: string) => void;
  onViewTransactions?: (fromIso: string, toIso: string) => void;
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

/** Format complete UTC calendar months (e.g. 2026-06-01 to 2026-07-01) as "June 2026", preserving exact dates for subtitle. */
function formatReportHeading(report: MonthlyReport | null): { heading: string; rangeText: string | null } {
  if (!report) {
    return { heading: 'Monthly Operations Report', rangeText: null };
  }
  const fromPart = report.date_from?.slice(0, 10) || '';
  const toPart = report.date_to?.slice(0, 10) || '';
  const isMtd = (report.period_label || '').includes('(MTD)');
  const match = /^(\d{4})-(\d{2})-01$/.exec(fromPart);
  if (match && !isMtd) {
    const year = Number(match[1]);
    const month = Number(match[2]);
    if (month >= 1 && month <= 12) {
      const nextYear = month === 12 ? year + 1 : year;
      const nextMonth = month === 12 ? 1 : month + 1;
      const expectedExclusiveTo = `${nextYear}-${String(nextMonth).padStart(2, '0')}-01`;
      if (toPart === expectedExclusiveTo) {
        const monthHeading = new Date(Date.UTC(year, month - 1, 1)).toLocaleDateString('en-US', {
          month: 'long',
          year: 'numeric',
          timeZone: 'UTC',
        });
        const inclusiveEnd = exclusiveToInclusiveDate(report.date_to);
        return { heading: monthHeading, rangeText: `${fromPart} to ${inclusiveEnd}` };
      }
    }
  }
  return { heading: report.period_label || 'Monthly Operations Report', rangeText: null };
}

function formatPct(count: number, total: number): string {
  if (total <= 0) return '0%';
  const pct = (count / total) * 100;
  return `${pct.toFixed(1).replace(/\.0$/, '')}%`;
}

const STATUS_ORDER: Record<string, number> = { succeeded: 0, failed: 1, pending: 2 };

export function ReportsView({
  report,
  dateFrom,
  dateTo,
  onReportUpdated,
  onViewTransactions,
  onDrillDownFailure,
}: ReportsViewProps) {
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
    if (!usePrevMonth && fromInput && toInput && fromInput > toInput) {
      setError('Start date must be on or before end date.');
      return;
    }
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

  const { heading, rangeText } = formatReportHeading(report);
  const statusEntries = Object.entries(report?.status_breakdown || {}).sort(
    ([a], [b]) => (STATUS_ORDER[a] ?? 99) - (STATUS_ORDER[b] ?? 99),
  );
  const failureEntries = Object.entries(report?.failure_codes || {}).sort(([, a], [, b]) => b - a);
  const maxStatus = Math.max(1, ...statusEntries.map(([, v]) => v));
  const maxFail = Math.max(1, ...failureEntries.map(([, v]) => v));
  const totalStatusCount = report?.total_transactions || statusEntries.reduce((sum, [, c]) => sum + c, 0);

  return (
    <>
      <div className="page-head" data-testid="report-heading">
        <p className="eyebrow">Reports</p>
        <h1>{heading}</h1>
        <p>
          {rangeText && <span className="mono report-range-tag" data-testid="report-date-range">{rangeText}</span>}
          {rangeText ? ' · ' : ''}
          Aggregated metrics and matching CSV export for the selected calendar period (UTC).
        </p>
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
        {report && onViewTransactions && (
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => onViewTransactions(report.date_from, report.date_to)}
            data-testid="view-transactions-btn"
          >
            View transactions <ArrowUpRight size={14} />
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
            <div className="metric metric-mint">
              <span>Settled revenue (INR)</span>
              <b>{formatInr(report.succeeded_amount_minor, report.currency)}</b>
            </div>
            <div className="metric metric-rose">
              <span>Failed volume (INR)</span>
              <b>{formatInr(report.failed_amount_minor, report.currency)}</b>
            </div>
            <div className="metric">
              <span>Attempted volume (INR)</span>
              <b>{formatInr(report.total_amount_minor, report.currency)}</b>
            </div>
            <div className="metric">
              <span>Transactions</span>
              <b>{report.total_transactions.toLocaleString('en-IN')}</b>
            </div>
          </div>

          {report.total_transactions === 0 && (
            <div className="empty" style={{ marginTop: 14 }}>
              No authorized payment activity in this period.
            </div>
          )}

          <div className="charts">
            <div className="metric chart-card" data-testid="status-distribution-card">
              <div className="chart-head">
                <span>Status distribution</span>
              </div>
              {statusEntries.length === 0 ? (
                <p className="muted">No records in range.</p>
              ) : (
                statusEntries.map(([st, count]) => {
                  const tone = st === 'succeeded' ? 'mint' : st === 'failed' ? 'rose' : 'amber';
                  const pct = formatPct(count, totalStatusCount);
                  return (
                    <div className="bar-row" key={st} data-testid={`status-row-${st}`}>
                      <span className="bar-label">
                        <span className={`dot tone-${tone}`} aria-hidden="true" />
                        {st.charAt(0).toUpperCase() + st.slice(1)}
                      </span>
                      <span className="bar-track" aria-hidden="true">
                        <i className={`bar-fill tone-${tone}`} style={{ width: `${(count / maxStatus) * 100}%` }} />
                      </span>
                      <span className="bar-values">
                        <b>{count.toLocaleString('en-IN')}</b>
                        <span className="bar-pct">{pct}</span>
                      </span>
                    </div>
                  );
                })
              )}
            </div>

            <div className="metric chart-card" data-testid="failure-reasons-card">
              <div className="chart-head">
                <span>Failure reasons {onDrillDownFailure ? '· click to inspect' : ''}</span>
              </div>
              {failureEntries.length === 0 ? (
                <p className="muted">No failures in this period.</p>
              ) : (
                failureEntries.map(([code, count]) => (
                  <button
                    type="button"
                    className="bar-row bar-row-interactive"
                    key={code}
                    data-testid={`failure-reason-${code}`}
                    onClick={() => onDrillDownFailure?.(code, report.date_from, report.date_to)}
                    title={`Inspect ${humanFailureReason(code)} payments in this range`}
                  >
                    <span className="bar-label">
                      <span className="dot tone-rose" aria-hidden="true" />
                      {humanFailureReason(code)}
                    </span>
                    <span className="bar-track" aria-hidden="true">
                      <i className="bar-fill tone-rose-iris" style={{ width: `${(count / maxFail) * 100}%` }} />
                    </span>
                    <span className="bar-values">
                      <b>{count.toLocaleString('en-IN')}</b>
                      <ArrowUpRight size={13} className="bar-arrow" aria-hidden="true" />
                    </span>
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
