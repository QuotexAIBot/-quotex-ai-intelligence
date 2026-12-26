import React, { useState } from 'react';
import { LuLoader, LuTriangleAlert } from 'react-icons/lu';

export const pct = (x: number | null | undefined, d = 1) => (x == null ? '—' : (x * 100).toFixed(d) + '%');
export const when = (t?: number | null) => (t ? new Date(t * 1000).toLocaleString([], { month: 'short', day: '2-digit', hour: '2-digit', minute: '2-digit' }) : '—');
export const tone = (s?: string) => /BULL|bull|up|^correct|BUY/.test(s || '') ? 'text-up' : /BEAR|bear|down|incorrect|SELL/.test(s || '') ? 'text-down' : 'text-warn';

export const Card = ({ title, children, className = '' }: any) => (
  <section className={'rounded-xl border border-line bg-panel p-4 min-w-0 ' + className}>
    {title && <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-dim">{title}</h2>}
    {children}
  </section>
);
export const Stat = ({ label, value, className = '' }: any) => (
  <div className="min-w-0"><div className="text-xs text-dim">{label}</div><div className={'truncate text-lg font-semibold ' + className}>{value}</div></div>
);
export const Banner = ({ children, kind = 'warn' }: any) => children ? (
  <div role="alert" className={'mb-3 flex gap-2 rounded-lg border p-3 text-sm ' + (kind === 'error' ? 'border-down/50 text-down' : kind === 'ok' ? 'border-up/50 text-up' : 'border-warn/40 text-warn')}>
    <LuTriangleAlert className="mt-0.5 shrink-0" /><div>{children}</div>
  </div>
) : null;
export const State = ({ q }: { q: { loading: boolean; error: string; data: any } }) => (
  <>{q.error && <Banner kind="error">{q.error}</Banner>}
    {q.loading && !q.data && <div className="flex items-center gap-2 p-4 text-dim"><LuLoader className="animate-spin" /> Loading…</div>}</>
);
export const Table = ({ head, rows, empty = 'Nothing yet.' }: { head: string[]; rows: any[][]; empty?: string }) => rows.length ? (
  <div className="overflow-x-auto"><table className="w-full whitespace-nowrap text-sm">
    <thead><tr>{head.map(h => <th key={h} className="border-b border-line px-2 py-1.5 text-left text-xs font-medium text-dim">{h}</th>)}</tr></thead>
    <tbody>{rows.map((r, i) => <tr key={i} className="border-b border-line/50">{r.map((c, j) => <td key={j} className="px-2 py-1.5">{c}</td>)}</tr>)}</tbody>
  </table></div>
) : <p className="text-sm text-dim">{empty}</p>;

/** Button that runs an async action and reports success or failure next to itself. */
export function Action({ onClick, children, primary, disabled, done }: any) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<[string, boolean] | null>(null);
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <button type="button" className={primary ? 'btn btn-primary' : 'btn'} disabled={busy || disabled} onClick={async () => {
        setBusy(true); setMsg(null);
        try { const r = await onClick(); setMsg([typeof r === 'string' ? r : done || 'Done', true]); }
        catch (e: any) { setMsg([e.message, false]); }
        finally { setBusy(false); }
      }}>{busy && <LuLoader className="animate-spin" />}{children}</button>
      {msg && <span className={'text-sm ' + (msg[1] ? 'text-up' : 'text-down')}>{msg[0]}</span>}
    </span>
  );
}

export const Toggle = ({ on, onChange, label }: { on: boolean; onChange(v: boolean): void; label: string }) => (
  <label className="flex cursor-pointer items-center gap-2 text-sm"><input type="checkbox" checked={on} onChange={e => onChange(e.target.checked)} />{label}</label>
);

export function Lines({ points, min, max, diagonal }: { points: [number, number][]; min?: number; max?: number; diagonal?: boolean }) {
  if (!points.length) return <p className="text-sm text-dim">Not enough data for a chart.</p>;
  const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
  const x0 = diagonal ? 0 : Math.min(...xs), x1 = diagonal ? 1 : Math.max(...xs), y0 = min ?? Math.min(...ys), y1 = max ?? Math.max(...ys);
  const X = (v: number) => 34 + ((v - x0) / (x1 - x0 || 1)) * 260, Y = (v: number) => 150 - ((v - y0) / (y1 - y0 || 1)) * 140;
  return (
    <svg viewBox="0 0 300 165" className="w-full max-w-xl" role="img">
      {[0, .5, 1].map(f => <g key={f}><line x1="34" x2="294" y1={Y(y0 + f * (y1 - y0))} y2={Y(y0 + f * (y1 - y0))} stroke="#1f2a3d" />
        <text x="30" y={Y(y0 + f * (y1 - y0)) + 3} textAnchor="end" fontSize="8" fill="#8393ad">{pct(y0 + f * (y1 - y0), 0)}</text></g>)}
      {diagonal && <line x1={X(0)} y1={Y(0)} x2={X(1)} y2={Y(1)} stroke="#8393ad" strokeDasharray="3" />}
      <polyline fill="none" stroke="var(--color-accent)" strokeWidth="1.5" points={points.map(p => `${X(p[0])},${Y(p[1])}`).join(' ')} />
      {points.length < 40 && points.map((p, i) => <circle key={i} cx={X(p[0])} cy={Y(p[1])} r="2" fill="var(--color-accent)" />)}
    </svg>
  );
}
