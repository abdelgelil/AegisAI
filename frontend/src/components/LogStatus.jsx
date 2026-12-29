import React from 'react';
import { Loader2, RefreshCw } from 'lucide-react';
import { LOG_LIMIT } from './auditData';

// Loading, error and refresh, shared by the pages built on the audit log.
export default function LogStatus({ events, error, reload }) {
  return (
    <>
      <div className="flex items-center justify-between gap-3 text-xs text-ink-muted print:hidden">
        <span>Live data from the audit log (latest {LOG_LIMIT} requests).</span>
        <button type="button" onClick={reload} className="flex items-center gap-1.5 hover:text-ink">
          <RefreshCw className="w-3 h-3" /> Refresh
        </button>
      </div>
      {error && (
        <p role="alert" className="rounded-lg border border-danger/30 bg-danger/10 px-4 py-3 text-sm text-danger">
          {error}
        </p>
      )}
      {events === null && <Loader2 aria-label="Loading" className="mx-auto w-6 h-6 animate-spin text-brand" />}
    </>
  );
}
