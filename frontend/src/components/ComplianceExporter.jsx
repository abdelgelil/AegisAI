import React from 'react';
import { FileJson, FileSpreadsheet, Printer } from 'lucide-react';
import { percent, summarize, useAuditLogs } from './auditData';
import LogStatus from './LogStatus';

function download(name, type, text) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

const button =
  'px-3 py-2 bg-canvas hover:bg-raised border border-line-strong rounded-lg text-xs font-medium text-ink flex items-center gap-2';

export default function ComplianceExporter() {
  const log = useAuditLogs();
  const events = log.events ?? [];
  const stats = summarize(events);
  const times = events.map((e) => new Date(e.created_at).getTime());
  const day = (ms) => new Date(ms).toLocaleDateString([], { dateStyle: 'medium' });
  const period = times.length ? `${day(Math.min(...times))} to ${day(Math.max(...times))}` : 'No requests recorded';

  const rows = [
    ['Requests recorded', stats.requests],
    ['Requests blocked', stats.blocked],
    ['Answers withheld', stats.withheld],
    ['Rerouted to the local model', stats.rerouted],
    ['Requests with poisoned content removed', stats.quarantined],
    ['Answers checked for faithfulness', stats.scored],
    ['Average faithfulness', percent(stats.faithfulness)],
  ];
  const categories = Object.entries(
    events.flatMap((e) => e.categories).reduce((all, name) => ({ ...all, [name]: (all[name] ?? 0) + 1 }), {})
  ).sort();

  const report = { generatedAt: new Date().toISOString(), period, metrics: Object.fromEntries(rows), eventsByCategory: Object.fromEntries(categories) };
  const stamp = report.generatedAt.slice(0, 10);
  const csv = [['Metric', 'Value'], ...rows, ...categories].map((r) => r.map((v) => `"${v}"`).join(',')).join('\n');

  return (
    <div className="space-y-4">
      <LogStatus {...log} />
      {log.events && !log.error && (
        <>
          <div className="flex flex-wrap justify-end gap-2 print:hidden">
            <button type="button" className={button} onClick={() => download(`aegis-report-${stamp}.json`, 'application/json', JSON.stringify(report, null, 2))}>
              <FileJson className="w-4 h-4 text-brand" /> Export JSON
            </button>
            <button type="button" className={button} onClick={() => download(`aegis-report-${stamp}.csv`, 'text/csv', csv)}>
              <FileSpreadsheet className="w-4 h-4 text-brand" /> Export CSV
            </button>
            <button type="button" className={button} onClick={() => window.print()}>
              <Printer className="w-4 h-4 text-brand" /> Print / PDF
            </button>
          </div>

          <article className="bg-surface border border-line rounded-xl p-8 print:border-none print:p-0 text-ink">
            <h2 className="text-lg font-bold">AegisAI activity report</h2>
            <p className="text-xs text-ink-muted mt-1">
              Period: {period} · Generated {new Date().toLocaleString()}
            </p>

            <h3 className="text-sm font-semibold mt-6 mb-2">Summary</h3>
            <table className="w-full text-sm">
              <tbody className="divide-y divide-line">
                {rows.map(([label, value]) => (
                  <tr key={label}>
                    <td className="py-2">{label}</td>
                    <td className="py-2 text-right font-mono">{value}</td>
                  </tr>
                ))}
              </tbody>
            </table>

            <h3 className="text-sm font-semibold mt-6 mb-2">Security events by OWASP LLM category</h3>
            {categories.length === 0 ? (
              <p className="text-sm text-ink-muted">None recorded.</p>
            ) : (
              <table className="w-full text-sm">
                <tbody className="divide-y divide-line">
                  {categories.map(([name, count]) => (
                    <tr key={name}>
                      <td className="py-2">{name}</td>
                      <td className="py-2 text-right font-mono">{count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            <p className="mt-6 text-xs text-ink-faint">
              This report summarises recorded activity. It is not a certification or a compliance audit.
            </p>
          </article>
        </>
      )}
    </div>
  );
}
