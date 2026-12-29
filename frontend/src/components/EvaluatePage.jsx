import React from 'react';
import ModelPicker from './ModelPicker';
import PromptPlayground from './PromptPlayground';
import RagTriadDiagnostics from './RagTriadDiagnostics';
import { VERDICTS, verdictOf } from './verdict';

const box = 'bg-surface border border-line rounded-xl p-5';

function Result({ result }) {
  const verdict = VERDICTS[verdictOf(result)];
  const telemetry = result.security_telemetry;
  const quarantined = result.security_verdict?.quarantined_chunk_ids?.length ?? 0;
  const detected = telemetry.detected_entities.filter((item) => item !== 'NONE');
  const score = result.faithfulness_score;
  const claims = result.unsupported_claims ?? [];
  const chunks = result.retrieved_chunks;

  return (
    <>
      <section className={box}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className={`text-sm font-semibold px-2 py-0.5 rounded border ${verdict.cls}`}>{verdict.label}</span>
          <span className="text-xs text-ink-muted">
            {score != null && `Faithfulness ${Math.round(score * 100)}% · `}
            {(result.latency_ms / 1000).toFixed(1)} s
          </span>
        </div>
        <p className="mt-2 text-xs text-ink-muted">Question: {result.query}</p>
        {!telemetry.blocked && (
          <p className="text-xs text-ink-muted">
            Answered by: {result.modelName}
            {telemetry.effective_execution_mode === 'byok' ? ' (your key)' : ' (local)'}
          </p>
        )}
        <p className="mt-3 text-sm text-ink whitespace-pre-wrap">
          {telemetry.blocked ? telemetry.message : result.answer}
        </p>
        {(detected.length > 0 || quarantined > 0 || telemetry.auto_rerouted) && (
          <ul className="mt-4 border-t border-line pt-3 text-xs text-ink-muted space-y-1">
            {detected.length > 0 && <li>Detected: {detected.join(', ').replace(/_/g, ' ')}</li>}
            {quarantined > 0 && <li>Poisoned chunks kept out of the answer: {quarantined}</li>}
            {telemetry.auto_rerouted && <li>Handled by the local model because of sensitive data.</li>}
          </ul>
        )}
      </section>

      {/* Scores only exist for answers built from documents */}
      {!telemetry.blocked && result.document_context_used && (
        <RagTriadDiagnostics metrics={result.evaluation} />
      )}

      {claims.length > 0 && (
        <section className={box}>
          <h2 className="text-base font-semibold text-ink mb-2">Claims the documents do not support</h2>
          <ul className="list-disc pl-5 text-sm text-ink space-y-1">
            {claims.map((claim, i) => (
              <li key={i}>{claim}</li>
            ))}
          </ul>
        </section>
      )}

      {chunks.length > 0 && (
        <section className={box}>
          <h2 className="text-base font-semibold text-ink mb-2">Sources used</h2>
          <ul className="space-y-2">
            {chunks.map((chunk) => (
              <li key={chunk.chunk_id}>
                <details className="rounded-lg border border-line bg-canvas px-3 py-2">
                  <summary className="cursor-pointer text-sm font-medium text-ink">
                    {chunk.source ?? 'Unknown file'}
                    <span className="ml-2 text-xs text-ink-muted">
                      {Math.round(chunk.similarity_score * 100)}% match
                    </span>
                  </summary>
                  <p className="mt-2 text-sm text-ink-muted whitespace-pre-wrap">{chunk.text}</p>
                </details>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

export default function EvaluatePage({ projectState, modelChoice, onModelChoice, result, error, isLoading, onEvaluate }) {
  const { projects, projectId, setProjectId } = projectState;

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
      <div className="lg:col-span-5 space-y-4">
        <label className={`${box} block text-sm text-ink-muted`}>
          Answer from
          <select
            value={projectId}
            onChange={(e) => setProjectId(e.target.value)}
            className="mt-1 block w-full rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-ink"
          >
            <option value="">No documents (general chat)</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        <ModelPicker value={modelChoice} onChange={onModelChoice} />
        <PromptPlayground onEvaluate={onEvaluate} isLoading={isLoading} />
      </div>

      <div aria-busy={isLoading} aria-live="polite" className="lg:col-span-7 space-y-4">
        {error && (
          <p role="alert" className="rounded-lg border border-danger/30 bg-danger/10 px-4 py-3 text-sm text-danger">
            {error}
          </p>
        )}
        {isLoading ? (
          <p className={`${box} text-sm text-ink-muted`}>Working. The local model can take a minute or more.</p>
        ) : result ? (
          <Result result={result} />
        ) : (
          !error && <p className={`${box} text-sm text-ink-muted`}>Ask a question to see the answer here.</p>
        )}
      </div>
    </div>
  );
}
