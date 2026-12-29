import React from 'react';
import { percent, summarize, useAuditLogs } from './auditData';
import EventTable from './EventTable';
import LogStatus from './LogStatus';

function Kpi({ label, value, hint }) {
  return (
    <div className="rounded-xl border border-line bg-surface p-4">
      <p className="text-xs uppercase tracking-wider text-ink-muted font-semibold">{label}</p>
      <p className="text-3xl font-bold font-mono mt-1 text-ink">{value}</p>
      <p className="text-xs text-ink-faint mt-1">{hint}</p>
    </div>
  );
}

export default function Overview() {
  const log = useAuditLogs();
  const stats = summarize(log.events ?? []);

  return (
    <div className="space-y-4">
      <LogStatus {...log} />
      {log.events && !log.error && (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <Kpi label="Requests" value={stats.requests} hint="Questions checked" />
            <Kpi label="Blocked" value={stats.blocked} hint="Stopped before the model" />
            <Kpi label="Security events" value={stats.threats} hint="Any detection" />
            <Kpi
              label="Avg faithfulness"
              value={percent(stats.faithfulness)}
              hint={`From ${stats.scored} checked ${stats.scored === 1 ? 'answer' : 'answers'}`}
            />
          </div>
          <section className="bg-surface border border-line rounded-xl p-5">
            <h2 className="text-base font-semibold text-ink pb-3 mb-3 border-b border-line">Recent activity</h2>
            <EventTable events={log.events.slice(0, 8)} empty="No requests yet. Ask a question on the Evaluate page." />
          </section>
        </>
      )}
    </div>
  );
}
