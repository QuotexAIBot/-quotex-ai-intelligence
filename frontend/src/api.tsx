import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';

declare const __API_URL__: string;

export const store = {
  get(k: string, d: any) { try { const v = localStorage.getItem('qai.' + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k: string, v: any) { try { localStorage.setItem('qai.' + k, JSON.stringify(v)); } catch { /* private mode */ } },
};

export async function api(path: string, opts: { method?: string; body?: any } = {}): Promise<any> {
  const token = store.get('token', '');
  let res: Response;
  try {
    res = await fetch(__API_URL__ + path, {
      method: opts.method || (opts.body ? 'POST' : 'GET'),
      headers: { ...(opts.body ? { 'Content-Type': 'application/json' } : {}), ...(token ? { Authorization: 'Bearer ' + token } : {}) },
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
  } catch { throw new Error('Cannot reach the server. A free host may still be waking up; retry in a minute.'); }
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && token && !path.startsWith('/api/auth/password')) { store.set('token', ''); location.reload(); }
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

export type Sel = { asset: string; timeframe: string; setAsset(a: string): void; setTimeframe(t: string): void;
  assets: any[]; config: any; user: any; reload(): void };
export const AppCtx = createContext<Sel>(null as any);
export const useApp = () => useContext(AppCtx);
export const query = (s: { asset: string; timeframe: string }) => `asset=${encodeURIComponent(s.asset)}&timeframe=${s.timeframe}`;
export const can = (user: any, role: 'analyst' | 'admin') => user.role === 'admin' || user.role === role;

/** Load on dependency change, optionally polling. Stale responses are ignored. */
export function useLoad<T = any>(fn: () => Promise<T>, deps: any[], everySec = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const seq = useRef(0);
  const run = useCallback(async (quiet = false) => {
    const me = ++seq.current;
    if (!quiet) { setLoading(true); setData(null); }
    try { const d = await fn(); if (me === seq.current) { setData(d); setError(''); } }
    catch (e: any) { if (me === seq.current) setError(e.message); }
    finally { if (me === seq.current) setLoading(false); }
  }, deps);
  useEffect(() => {
    run();
    if (!everySec) return;
    const t = setInterval(() => run(true), everySec * 1000);
    return () => clearInterval(t);
  }, [run, everySec]);
  return { data, error, loading, reload: () => run(true) };
}
