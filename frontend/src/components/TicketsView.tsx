import type { Ticket } from '../types';

interface TicketsViewProps {
  tickets: Ticket[];
}

export function TicketsView({ tickets }: TicketsViewProps) {
  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <p className="eyebrow">SUPPORT OPERATIONS / TICKETS</p>
          <h2>Workspace Tickets</h2>
        </div>
        <span className="badge neutral">{tickets.length} total</span>
      </div>

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Payment Ref</th>
              <th>Merchant (Synthetic)</th>
              <th>Failure Code</th>
              <th>Summary</th>
              <th>Status</th>
              <th>Created By</th>
            </tr>
          </thead>
          <tbody>
            {tickets.map((tk) => (
              <tr key={tk.id}>
                <td className="mono">{tk.transaction_reference || tk.transaction_id.slice(0, 8)}</td>
                <td>{tk.customer_label || '—'}</td>
                <td className="mono muted">{tk.failure_code || '—'}</td>
                <td>{tk.summary}</td>
                <td>
                  <span className={`badge status-${tk.status}`}>{tk.status}</span>
                </td>
                <td className="muted-copy">{tk.created_by_name || tk.created_by}</td>
              </tr>
            ))}
            {tickets.length === 0 && (
              <tr>
                <td colSpan={6} className="empty-cell">
                  No tickets created yet.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
