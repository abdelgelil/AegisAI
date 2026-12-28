import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AlertTriangle, FileText, Loader2, UploadCloud } from 'lucide-react';
import * as api from './api';

const box = 'bg-surface border border-line rounded-xl p-5';
const field = 'rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-ink';
const button =
  'rounded-lg bg-brand-strong hover:bg-brand px-4 py-2 text-sm font-semibold text-canvas disabled:bg-raised disabled:text-ink-muted flex items-center gap-2';

function ErrorNote({ children }) {
  return (
    <p role="alert" className="rounded-lg border border-danger/30 bg-danger/10 px-4 py-3 text-sm text-danger">
      {children}
    </p>
  );
}

export default function KnowledgeBaseAnalysis({ projectState }) {
  const { projects, projectId, setProjectId, create, error: projectError } = projectState;
  const [documents, setDocuments] = useState({ projectId: '', list: [] });
  const [name, setName] = useState('');
  const [progress, setProgress] = useState('');
  const [errors, setErrors] = useState([]);
  const fileInput = useRef(null);

  const load = useCallback((id) => {
    if (!id) return Promise.resolve();
    return api
      .listDocuments(id)
      .then((list) => setDocuments({ projectId: id, list }))
      .catch((err) => setErrors((all) => [...all, err.message]));
  }, []);

  useEffect(() => {
    load(projectId);
  }, [projectId, load]);

  const addProject = async (e) => {
    e.preventDefault();
    if (!name.trim()) return;
    setErrors([]);
    try {
      await create(name.trim());
      setName('');
    } catch (err) {
      setErrors([err.message]);
    }
  };

  const upload = async (e) => {
    const files = Array.from(e.target.files ?? []);
    e.target.value = '';
    setErrors([]);
    for (const file of files) {
      setProgress(`Uploading ${file.name}...`);
      try {
        await api.uploadDocument(projectId, file);
      } catch (err) {
        setErrors((all) => [...all, `${file.name}: ${err.message}`]);
      }
    }
    await load(projectId);
    setProgress('');
  };

  // Never show one project's files under another while the new list loads.
  const list = documents.projectId === projectId ? documents.list : [];

  return (
    <div className="space-y-4">
      {projectError && <ErrorNote>{projectError}</ErrorNote>}
      {errors.map((message) => (
        <ErrorNote key={message}>{message}</ErrorNote>
      ))}

      <section className={`${box} flex flex-wrap items-end justify-between gap-4`}>
        <label className="text-sm text-ink-muted">
          Project
          <select
            value={projectId}
            onChange={(e) => setProjectId(e.target.value)}
            disabled={!!progress}
            className={`${field} mt-1 block min-w-56`}
          >
            {projects.length === 0 && <option value="">No projects yet</option>}
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        <form onSubmit={addProject} className="flex gap-2">
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={160}
            aria-label="New project name"
            placeholder="New project name"
            className={field}
          />
          <button type="submit" disabled={!name.trim()} className={button}>
            Create
          </button>
        </form>
      </section>

      <section className={box}>
        <div className="flex flex-wrap items-center justify-between gap-3 pb-3 mb-3 border-b border-line">
          <div>
            <h2 className="text-base font-semibold text-ink">Documents</h2>
            <p className="text-xs text-ink-muted" aria-live="polite">
              {progress || 'PDF, TXT or Markdown, up to 25 MB each.'}
            </p>
          </div>
          <input ref={fileInput} type="file" accept=".pdf,.txt,.md" multiple onChange={upload} className="hidden" />
          <button
            type="button"
            onClick={() => fileInput.current?.click()}
            disabled={!projectId || !!progress}
            className={button}
          >
            {progress ? <Loader2 className="w-4 h-4 animate-spin" /> : <UploadCloud className="w-4 h-4" />}
            Upload
          </button>
        </div>

        {list.length === 0 ? (
          <p className="py-8 text-center text-sm text-ink-muted">
            {projectId ? 'No documents in this project.' : 'Create a project to start uploading.'}
          </p>
        ) : (
          <ul className="divide-y divide-line">
            {list.map((doc) => (
              <li key={doc.documentId} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <span className="flex items-center gap-2 text-sm font-medium text-ink">
                  <FileText className="w-4 h-4 text-ink-faint" /> {doc.filename}
                </span>
                <span className="flex items-center gap-3 text-xs text-ink-muted">
                  {doc.chunks} {doc.chunks === 1 ? 'chunk' : 'chunks'}
                  {doc.flaggedChunks > 0 && (
                    <span className="flex items-center gap-1 rounded border border-danger/30 bg-danger/10 px-2 py-0.5 font-semibold text-danger">
                      <AlertTriangle className="w-3 h-3" /> {doc.flaggedChunks} flagged, not used in answers
                    </span>
                  )}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
