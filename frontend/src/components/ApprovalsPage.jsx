import React, { useCallback, useEffect, useState } from 'react';
import { Loader2, RefreshCw } from 'lucide-react';
import { approveUser, listPendingUsers } from './authApi';

export default function ApprovalsPage() {
  const [users, setUsers] = useState(null); // null = still loading
  const [error, setError] = useState('');
  const [busyId, setBusyId] = useState(null);

  const load = useCallback(
    () =>
      listPendingUsers()
        .then((list) => {
          setUsers(list);
          setError('');
        })
        .catch((err) => {
          setUsers([]);
          setError(err.message);
        }),
    []
  );

  useEffect(() => {
    load();
  }, [load]);

  const approve = async (id) => {
    setBusyId(id);
    try {
      await approveUser(id);
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section className="bg-surface border border-line rounded-xl p-5">
      <div className="flex items-center justify-between gap-3 pb-3 mb-3 border-b border-line">
        <h2 className="text-base font-semibold text-ink">Waiting for approval</h2>
        <button
          type="button"
          onClick={load}
          className="flex items-center gap-1.5 text-xs text-ink-muted hover:text-ink"
        >
          <RefreshCw className="w-3 h-3" /> Refresh
        </button>
      </div>

      {error && (
        <p role="alert" className="mb-3 rounded-lg border border-danger/30 bg-danger/10 px-4 py-3 text-sm text-danger">
          {error}
        </p>
      )}

      {users === null ? (
        <Loader2 aria-label="Loading" className="mx-auto my-8 w-6 h-6 animate-spin text-brand" />
      ) : users.length === 0 ? (
        !error && <p className="py-8 text-center text-sm text-ink-muted">No accounts are waiting.</p>
      ) : (
        <ul className="divide-y divide-line">
          {users.map((user) => (
            <li key={user.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <div className="min-w-0">
                <p className="text-sm font-medium text-ink">{user.fullName}</p>
                <p className="text-xs text-ink-muted">
                  {user.email} · {user.position}
                </p>
              </div>
              <button
                type="button"
                onClick={() => approve(user.id)}
                disabled={busyId !== null}
                className="rounded-lg bg-brand-strong hover:bg-brand px-4 py-2 text-sm font-semibold text-canvas disabled:bg-raised disabled:text-ink-muted"
              >
                {busyId === user.id ? 'Approving...' : 'Approve'}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
