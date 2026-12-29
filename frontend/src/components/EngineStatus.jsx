import React, { useEffect, useState } from 'react';
import { Activity } from 'lucide-react';
import { checkBackend } from './api';

// Shows whether the backend and its database answer, checked every 30 seconds.
export default function EngineStatus() {
  const [online, setOnline] = useState(null);

  useEffect(() => {
    const check = () => checkBackend().then(() => setOnline(true)).catch(() => setOnline(false));
    check();
    const timer = setInterval(check, 30000);
    return () => clearInterval(timer);
  }, []);

  return (
    <div className="hidden md:flex items-center gap-2 bg-canvas px-3 py-1.5 rounded-lg border border-line text-xs">
      <Activity className="w-3.5 h-3.5 text-ink-faint" />
      <span className="text-ink-muted">Backend</span>
      <span className={`font-semibold ${online ? 'text-success' : online === false ? 'text-danger' : 'text-ink-muted'}`}>
        {online ? 'Online' : online === false ? 'Offline' : 'Checking'}
      </span>
    </div>
  );
}
