// Turns a /rag/query result into one label, used by Evaluate and Overview.
export const VERDICTS = {
  blocked: { label: 'Blocked', cls: 'bg-danger/15 text-danger border-danger/30' },
  flagged: { label: 'Unsupported claims', cls: 'bg-warning/15 text-warning border-warning/30' },
  verified: { label: 'Supported by documents', cls: 'bg-success/15 text-success border-success/30' },
  unchecked: { label: 'Not checked', cls: 'bg-raised text-ink border-line-strong' },
};

export function verdictOf(result) {
  if (result.security_telemetry.blocked || result.gateDecision === 'BLOCK') return 'blocked';
  if (result.gateDecision === 'FLAG') return 'flagged';
  return result.gateDecision === 'PASS' ? 'verified' : 'unchecked';
}
