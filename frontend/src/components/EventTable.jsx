import React from 'react';

export const SEVERITY_BADGE = {
  Critical: 'bg-danger/15 text-danger border-danger/30',
  High: 'bg-warning/15 text-warning border-warning/30',
  Medium: 'bg-raised text-ink border-line-strong',
};

export default function EventTable({ events, empty }) {
  if (events.length === 0) return <p className="py-8 text-center text-sm text-ink-muted">{empty}</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="text-xs uppercase tracking-wider text-ink-muted">
          <tr>
            {['Time', 'Event', 'OWASP category', 'Severity', 'Action', 'Model', 'Faithfulness'].map((h) => (
              <th key={h} className="py-2 pr-3 font-semibold">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {events.map((e) => (
            <tr key={e.request_id}>
              <td className="py-2.5 pr-3 font-mono text-xs text-ink-muted whitespace-nowrap">
                {new Date(e.created_at).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' })}
              </td>
              <td className="py-2.5 pr-3 text-ink font-medium">{e.types.join(' + ') || 'Question'}</td>
              <td className="py-2.5 pr-3 text-ink-muted">{e.categories.join('; ') || '—'}</td>
              <td className="py-2.5 pr-3">
                {e.threat ? (
                  <span className={`text-xs font-semibold px-2 py-0.5 rounded border ${SEVERITY_BADGE[e.threat.severity]}`}>
                    {e.threat.severity}
                  </span>
                ) : (
                  '—'
                )}
              </td>
              <td className="py-2.5 pr-3 text-ink">{e.action}</td>
              <td className="py-2.5 pr-3 text-ink-muted">{e.action === 'Request blocked' ? '—' : e.model_used}</td>
              <td className="py-2.5 pr-3 font-mono">
                {e.faithfulness_score == null ? '—' : `${Math.round(e.faithfulness_score * 100)}%`}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
