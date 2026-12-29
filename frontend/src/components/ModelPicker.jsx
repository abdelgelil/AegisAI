import React, { useState } from 'react';
import { validateKey } from './api';

// The model names are only examples; any model the provider offers can be typed.
const PROVIDERS = [
  { id: 'openai', label: 'OpenAI', example: 'gpt-4o-mini' },
  { id: 'anthropic', label: 'Anthropic', example: 'claude-haiku-5-5' },
  { id: 'gemini', label: 'Google Gemini', example: 'gemini-2.5-flash' },
  { id: 'groq', label: 'Groq', example: 'llama-3.1-8b-instant' },
  { id: 'openrouter', label: 'OpenRouter', example: 'meta-llama/llama-3.1-8b-instruct' },
];

export const DEFAULT_MODEL_CHOICE = { source: 'local', provider: 'openai', model: '', apiKey: '' };

const field = 'mt-1 block w-full rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-ink';

export default function ModelPicker({ value, onChange }) {
  const [check, setCheck] = useState(null);
  const [checking, setChecking] = useState(false);
  const provider = PROVIDERS.find((p) => p.id === value.provider) ?? PROVIDERS[0];

  const update = (changes) => {
    setCheck(null);
    onChange({ ...value, ...changes });
  };

  const testKey = async () => {
    setChecking(true);
    setCheck(null);
    try {
      setCheck(await validateKey(value.provider, value.model.trim(), value.apiKey.trim()));
    } catch (err) {
      setCheck({ valid: false, message: err.message });
    } finally {
      setChecking(false);
    }
  };

  return (
    <fieldset className="bg-surface border border-line rounded-xl p-5 text-sm text-ink-muted">
      <legend className="sr-only">Model</legend>
      <p aria-hidden="true">Model</p>
      <div className="mt-2 flex flex-wrap gap-4 text-ink">
        {[
          ['local', 'AegisAI local model'],
          ['byok', 'Bring your own key'],
        ].map(([id, label]) => (
          <label key={id} className="flex items-center gap-2">
            <input
              type="radio"
              name="model-source"
              checked={value.source === id}
              onChange={() => update({ source: id })}
              className="accent-brand"
            />
            {label}
          </label>
        ))}
      </div>

      {value.source === 'byok' && (
        <div className="mt-4 space-y-3">
          <label className="block">
            Provider
            <select
              value={value.provider}
              onChange={(e) => update({ provider: e.target.value, model: '', apiKey: '' })}
              className={field}
            >
              {PROVIDERS.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.label}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            Model name
            <input
              value={value.model}
              onChange={(e) => update({ model: e.target.value })}
              placeholder={`for example ${provider.example}`}
              autoComplete="off"
              spellCheck="false"
              className={field}
            />
          </label>
          <label className="block">
            API key
            <input
              type="password"
              value={value.apiKey}
              onChange={(e) => update({ apiKey: e.target.value })}
              autoComplete="off"
              spellCheck="false"
              className={field}
            />
          </label>
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={testKey}
              disabled={checking || !value.model.trim() || !value.apiKey.trim()}
              className="rounded-lg border border-line-strong px-3 py-1.5 text-sm font-medium text-ink hover:bg-raised disabled:opacity-50"
            >
              {checking ? 'Testing…' : 'Test key'}
            </button>
            {check && (
              <span role="status" className={check.valid ? 'text-success' : 'text-danger'}>
                {check.message}
              </span>
            )}
          </div>
          <p className="text-xs">
            The key is not saved and is forgotten when you sign out or reload. Your question and the matching
            document passages are sent to the provider. If they contain personal data or secrets, the local model
            answers instead.
          </p>
        </div>
      )}
    </fieldset>
  );
}
