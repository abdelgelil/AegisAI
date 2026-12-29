// Turns audit log rows into what Overview, Threat Matrix and Compliance show.
// The log never stores prompts, only labels and routing decisions.
import { useCallback, useEffect, useState } from 'react';
import { listAuditLogs } from './api';

export const LOG_LIMIT = 500;

const has = (event, ...labels) => labels.some((label) => event.labels.includes(label));

// Severity and OWASP (LLM Top 10, 2025) mapping are this project's own rules.
const THREATS = [
  { match: ['API_KEY_OR_SECRET', 'CREDIT_CARD'], type: 'Secret or card number', owasp: 'LLM02: Sensitive Information Disclosure', severity: 'Critical' },
  { match: ['PROMPT_INJECTION'], type: 'Prompt injection', owasp: 'LLM01: Prompt Injection', severity: 'High' },
  { match: ['JAILBREAK'], type: 'Jailbreak attempt', owasp: 'LLM01: Prompt Injection', severity: 'High' },
  { match: ['POISONED_CHUNK'], type: 'Poisoned document content', owasp: 'LLM01: Prompt Injection (indirect)', severity: 'High' },
  { match: ['UNSAFE_CONTENT'], type: 'Unsafe content', owasp: 'LLM05: Improper Output Handling', severity: 'High' },
  { match: ['PII', 'EMAIL', 'PHONE', 'SSN', 'NATIONAL_ID'], type: 'Personal data', owasp: 'LLM02: Sensitive Information Disclosure', severity: 'Medium' },
  { match: ['DETECTOR_ERROR'], type: 'Scanner failure', owasp: 'Not mapped', severity: 'Medium' },
];

function actionFor(event) {
  // Rows written before the BLOCKED marker existed are recognised by category.
  if (has(event, 'BLOCKED', 'PROMPT_INJECTION', 'JAILBREAK', 'DETECTOR_ERROR')) return 'Request blocked';
  if (has(event, 'WITHHELD')) return 'Answer withheld';
  if (event.auto_rerouted) return 'Rerouted to local model';
  if (has(event, 'POISONED_CHUNK')) return 'Chunk kept out of answer';
  return 'Recorded, processed locally';
}

export function describe(row) {
  const event = { ...row, labels: (row.threat_category || 'NONE').split(',') };
  // One request can trigger several detections. The list is ordered by severity.
  const threats = THREATS.filter((t) => has(event, ...t.match));
  const threat = threats[0];
  return {
    ...event,
    id: row.request_id.slice(0, 8),
    threat: threat ?? null,
    types: threats.map((t) => t.type),
    categories: [...new Set(threats.map((t) => t.owasp))],
    action: threat ? actionFor(event) : 'Allowed',
  };
}

export function summarize(events) {
  const scored = events.filter((e) => e.faithfulness_score != null);
  const count = (action) => events.filter((e) => e.action === action).length;
  return {
    requests: events.length,
    threats: events.filter((e) => e.threat).length,
    blocked: count('Request blocked'),
    withheld: count('Answer withheld'),
    rerouted: events.filter((e) => e.auto_rerouted).length,
    quarantined: events.filter((e) => e.labels.includes('POISONED_CHUNK')).length,
    scored: scored.length,
    faithfulness: scored.length
      ? scored.reduce((sum, e) => sum + e.faithfulness_score, 0) / scored.length
      : null,
  };
}

export const percent = (score) => (score == null ? '—' : `${Math.round(score * 100)}%`);

export function useAuditLogs() {
  const [state, setState] = useState({ events: null, error: '' });
  const load = useCallback(
    () =>
      listAuditLogs()
        .then((rows) => setState({ events: rows.map(describe), error: '' }))
        .catch((err) => setState({ events: [], error: err.message })),
    []
  );
  useEffect(() => {
    load();
  }, [load]);
  return { ...state, reload: load };
}
