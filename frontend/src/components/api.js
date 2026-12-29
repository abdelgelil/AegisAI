// Calls for projects, documents and questions. Sign-in calls live in authApi.js.
import { AuthError, isMock } from './authApi';

const API_URL = import.meta.env.VITE_API_URL || '';

function messageFrom(data) {
  if (Array.isArray(data.detail)) return data.detail.map((d) => d.msg).join('. ');
  return typeof data.detail === 'string' ? data.detail : data.detail?.message;
}

async function call(path, options = {}) {
  if (isMock) throw new AuthError('This page needs the backend. Set VITE_API_URL and restart the frontend.');
  let res;
  try {
    res = await fetch(`${API_URL}${path}`, { credentials: 'include', ...options });
  } catch {
    throw new AuthError('Cannot reach the server. Check that the backend is running.');
  }
  const data = await res.json().catch(() => ({}));
  return { res, data };
}

async function json(path, options) {
  const { res, data } = await call(path, options);
  if (!res.ok) throw new AuthError(messageFrom(data) || `Request failed (${res.status}).`, res.status);
  return data;
}

const post = (body) => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
});

export const listAuditLogs = () => json('/audit/logs?limit=500');
export const checkBackend = () => json('/db-check');
export const listProjects = () => json('/projects/');
export const createProject = (name) => json('/projects/', post({ name }));
export const listDocuments = (projectId) => json(`/documents/?projectId=${encodeURIComponent(projectId)}`);

export function uploadDocument(projectId, file) {
  const form = new FormData();
  form.append('project_id', projectId);
  form.append('file', file);
  return json('/documents/upload', { method: 'POST', body: form });
}

// A blocked question comes back as 403 with a normal result body, so it is not an error.
export const validateKey = (provider, model, apiKey) =>
  json('/llm/validate-key', post({ provider, model, api_key: apiKey }));

// With "bring your own key", the key travels in a header and is never part of the saved request.
export async function askQuestion(query, projectId, choice) {
  const body = projectId ? { query, projectId } : { query };
  const byok = choice?.source === 'byok';
  if (byok) Object.assign(body, { provider: choice.provider, model: choice.model.trim() });
  const options = post(body);
  if (byok) options.headers['X-Provider-Api-Key'] = choice.apiKey.trim();
  const { res, data } = await call('/rag/query', options);
  if (res.ok || (res.status === 403 && data.security_telemetry?.blocked)) return data;
  throw new AuthError(messageFrom(data) || `Request failed (${res.status}).`, res.status);
}
