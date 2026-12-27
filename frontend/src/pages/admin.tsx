import React, { useEffect, useState } from 'react';
import { api, can, store, useApp, useLoad } from '../api';
import { Action, Banner, Card, Stat, State, Table, Toggle, pct, when } from '../ui';

const PATTERNS = ['Hammer', 'Inverted Hammer', 'Shooting Star', 'Hanging Man', 'Bullish Engulfing', 'Bearish Engulfing', 'Morning Star', 'Evening Star', 'Doji', 'Dragonfly Doji', 'Gravestone Doji', 'Long-legged Doji', 'Three White Soldiers', 'Three Black Crows', 'Piercing Pattern', 'Dark Cloud Cover', 'Tweezer Top', 'Tweezer Bottom', 'Bullish Harami', 'Bearish Harami', 'Bullish Marubozu', 'Bearish Marubozu', 'Spinning Top', 'Rising Three Methods', 'Falling Three Methods', 'Inside Bar', 'Outside Bar'];

/** Editor for one settings object: numbers, switches, text and number lists. */
function SettingForm({ name, value, onSaved }: any) {
  const [v, setV] = useState<any>(value);
  const field = (obj: any, path: string[]): any => Object.entries<any>(obj).map(([k, x]) => {
    const p = [...path, k];
    const put = (nv: any) => { const c = structuredClone(v); let t = c; p.slice(0, -1).forEach(s => t = t[s]); t[k] = nv; setV(c); };
    if (x && typeof x === 'object' && !Array.isArray(x)) return Object.keys(x).length ? <fieldset key={k} className="rounded-lg border border-line p-2"><legend className="px-1 text-xs text-dim">{k}</legend><div className="grid gap-2">{field(x, p)}</div></fieldset> : null;
    if (typeof x === 'boolean') return <Toggle key={k} label={k} on={x} onChange={put} />;
    if (Array.isArray(x)) return <label key={k} className="text-xs text-dim">{k} (comma separated)<input className="input" defaultValue={x.join(',')} onChange={e => put(e.target.value.split(',').map(s => s.trim()).filter(Boolean).map(s => isNaN(Number(s)) ? s : Number(s)))} /></label>;
    return <label key={k} className="text-xs text-dim">{k}<input className="input" type={typeof x === 'number' ? 'number' : 'text'} step="any" value={x} onChange={e => put(typeof x === 'number' && e.target.value !== '' ? Number(e.target.value) : e.target.value)} /></label>;
  });
  return (
    <div><div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">{field(v, [])}</div>
      <div className="mt-3"><Action primary done="Saved" onClick={async () => { await api('/api/admin/settings', { method: 'PUT', body: { [name]: v } }); await onSaved(); }}>Save</Action></div></div>
  );
}

function useSettings() {
  return useLoad(() => api('/api/admin/settings'), []);
}

export function ModelSettings() {
  const s = useApp(), admin = can(s.user, 'admin');
  const q = useLoad(() => api('/api/model/status'), []);
  const set = useLoad(() => admin ? api('/api/admin/settings') : Promise.resolve(null), []);
  const active = q.data?.find((m: any) => m.active && m.asset_id === s.asset && m.timeframe === s.timeframe);
  return (
    <div className="grid gap-4">
      <Card title={`Model for ${s.asset} ${s.timeframe}`}><State q={q} />
        {active ? <>
          {!active.has_edge && <Banner>No measurable edge on unseen data, so predictions return WAIT. Retraining on the same data will not fix that.</Banner>}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4"><Stat label="Version" value={active.id} /><Stat label="Algorithm" value={active.algorithm} /><Stat label="Unseen-data accuracy" value={pct(active.metrics.test.accuracy)} /><Stat label="99% lower bound" value={pct(active.metrics.test.accuracy_ci_low)} />
            <Stat label="Signal-only accuracy" value={pct(active.metrics.signal_test?.accuracy)} /><Stat label="Signal-only 99% lower bound" value={pct(active.metrics.signal_test?.accuracy_ci_low)} /><Stat label="Brier / no-skill" value={`${active.metrics.test.brier} / ${active.metrics.test.brier_baseline}`} /><Stat label="Train / test rows" value={`${active.metrics.train_rows} / ${active.metrics.test_rows}`} /><Stat label="Data source" value={active.metrics.data_source} /></div>
          <h3 className="mt-3 text-xs text-dim">Feature importance (permutation, unseen data)</h3>
          <Table head={['Feature', 'Importance']} rows={active.metrics.importance.map((i: any) => [i.feature, i.importance.toFixed(5)])} />
        </> : <p className="text-sm text-dim">No model trained yet. Needs at least 600 usable candles.</p>}
        {admin && <div className="mt-3"><Action primary done="Model trained" onClick={async () => { await api('/api/model/train', { body: { asset: s.asset, timeframe: s.timeframe } }); await q.reload(); }}>Train model</Action></div>}
      </Card>
      {set.data && <Card title="Training configuration"><SettingForm name="model" value={set.data.model} onSaved={set.reload} /></Card>}
      <Card title="Model versions">{q.data && <Table head={['Version', 'Asset', 'TF', 'Algorithm', 'Accuracy', 'Edge', 'Active']} rows={q.data.map((m: any) => [m.id, m.asset_id, m.timeframe, m.algorithm, pct(m.metrics.test.accuracy), m.has_edge ? 'yes' : 'no', m.active ? '●' : ''])} />}</Card>
    </div>
  );
}

export function DataSources() {
  const s = useApp(), admin = can(s.user, 'admin'), analyst = can(s.user, 'analyst');
  const q = useLoad(() => api('/api/data-sources'), []);
  const [text, setText] = useState('');
  return (
    <div className="grid gap-4">
      <Banner>Quotex offers no public data API that this project relies on. Live Quotex data is unavailable unless you connect a feed you are authorised to use. No passwords, cookies or trading automation.</Banner>
      <Card title={`Import CSV into ${s.asset} ${s.timeframe}`}>
        <p className="mb-2 text-sm text-dim">Header: time,open,high,low,close,volume. Time is ISO-8601 or Unix seconds, UTC. Only closed candles are accepted.</p>
        <input type="file" accept=".csv,text/csv" aria-label="CSV file" className="mb-2 block text-sm" onChange={async e => setText(await e.target.files?.[0]?.text() || '')} />
        <textarea className="input h-28 font-mono text-xs" aria-label="CSV text" value={text} onChange={e => setText(e.target.value)} placeholder="time,open,high,low,close,volume" />
        <div className="mt-2 flex flex-wrap gap-2">
          <Action primary disabled={!analyst || !text} onClick={async () => { const r = await api('/api/candles/import', { body: { asset: s.asset, timeframe: s.timeframe, csv: text } }); return `Imported ${r.imported}, duplicates ${r.duplicates_skipped}, rejected ${r.rejected}`; }}>Import</Action>
          <Action disabled={!analyst || !q.data?.live_configured} onClick={async () => { const r = await api('/api/candles/sync', { body: { asset: s.asset, timeframe: s.timeframe } }); return `Imported ${r.imported}`; }}>Sync live feed</Action>
        </div>
        {q.data && !q.data.live_configured && <p className="mt-2 text-xs text-dim">Live feed not configured on the server.</p>}
      </Card>
      <Card title="Data sources"><State q={q} />{q.data && <Table head={['Source', 'Type', 'Description', 'Enabled']} rows={q.data.sources.map((d: any) => [d.name, d.kind, d.description,
        <input type="checkbox" aria-label={'enable ' + d.id} checked={!!d.enabled} disabled={!admin} onChange={async e => { await api('/api/data-sources/toggle', { body: { id: d.id, enabled: e.target.checked } }); q.reload(); }} />])} />}</Card>
    </div>
  );
}

export function UserSettings() {
  const s = useApp();
  const [refresh, setRefresh] = useState(store.get('refresh', 15));
  const [pw, setPw] = useState({ current: '', new: '' });
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="Preferences (this device)">
        <label className="text-xs text-dim">Auto refresh<select className="input" value={refresh} onChange={e => { setRefresh(+e.target.value); store.set('refresh', +e.target.value); }}>{[0, 5, 15, 30, 60].map(n => <option key={n} value={n}>{n ? `every ${n} s` : 'off'}</option>)}</select></label>
        <p className="mt-2 text-xs text-dim">Your selected asset and timeframe are remembered automatically.</p>
      </Card>
      <Card title="Account"><Stat label="Signed in as" value={s.user.email} /><Stat label="Role" value={s.user.role} />
        {s.config.auth === 'local' ? <div className="mt-3 grid gap-2">{(['current', 'new'] as const).map(k => <input key={k} type="password" className="input" placeholder={k + ' password'} aria-label={k + ' password'} value={pw[k]} onChange={e => setPw({ ...pw, [k]: e.target.value })} />)}
          <Action done="Password changed" onClick={() => api('/api/auth/password', { body: pw })}>Change password</Action></div> : <p className="mt-2 text-sm text-dim">Passwords are managed by Supabase Auth.</p>}
      </Card>
    </div>
  );
}

const TABS = ['Website', 'Assets', 'Timeframes', 'Indicators', 'Patterns', 'Thresholds', 'Backtest', 'Security', 'Users', 'Database', 'Logs'];

export function Admin() {
  const s = useApp();
  const [tab, setTab] = useState('Website');
  const set = useSettings();
  const save = async () => { await set.reload(); s.reload(); };
  const isAdmin = can(s.user, 'admin');
  const scheduler = useLoad(() => isAdmin ? api('/api/admin/scheduler') : Promise.resolve(null), []);
  if (!isAdmin) return <Banner kind="error">Administrator access is required.</Banner>;
  const d = set.data;
  return (
    <div className="grid gap-4">
      <Card title="Automatic next-candle scheduler"><State q={scheduler} />{scheduler.data && <><div className="grid grid-cols-2 gap-3 sm:grid-cols-4"><Stat label="Enabled" value={scheduler.data.enabled ? 'Yes' : 'No'} /><Stat label="Running" value={scheduler.data.running ? 'Yes' : 'No'} /><Stat label="Interval" value={`${scheduler.data.interval_seconds}s`} /><Stat label="Authorised feed" value={scheduler.data.live_feed_configured ? 'Configured' : 'Not configured'} /></div><p className="mt-2 text-xs text-dim">Enable with QAI_SCHEDULER_ENABLED=1 in the backend host environment. This scheduler only records forecasts; it never trades.</p><Action disabled={!can(s.user, 'admin')} onClick={async () => { await api('/api/admin/scheduler/run', { body: {} }); await scheduler.reload(); }}>Run one check now</Action></>}</Card>
      <div>
      <div className="mb-3 flex gap-2 overflow-x-auto">{TABS.map(t => <button key={t} className={'btn shrink-0 ' + (t === tab ? 'btn-primary' : '')} onClick={() => setTab(t)}>{t}</button>)}</div>
      <Card title={tab}><State q={set} />{d && <>
        {tab === 'Website' && <SettingForm name="website" value={d.website} onSaved={save} />}
        {tab === 'Indicators' && <SettingForm name="indicators" value={d.indicators} onSaved={save} />}
        {tab === 'Thresholds' && <><Banner>Turning require_edge off shows directions from models that have not proven any skill.</Banner><SettingForm name="thresholds" value={d.thresholds} onSaved={save} /></>}
        {tab === 'Backtest' && <SettingForm name="backtest" value={d.backtest} onSaved={save} />}
        {tab === 'Security' && <SettingForm name="security" value={d.security} onSaved={save} />}
        {tab === 'Timeframes' && <ListToggle all={['1m', '5m', '15m', '30m', '1h']} on={d.timeframes} save={async (v: string[]) => { await api('/api/admin/settings', { method: 'PUT', body: { timeframes: v } }); await save(); }} />}
        {tab === 'Patterns' && <ListToggle all={PATTERNS} on={PATTERNS.filter(p => !d.patterns_disabled.includes(p))} save={async (v: string[]) => { await api('/api/admin/settings', { method: 'PUT', body: { patterns_disabled: PATTERNS.filter(p => !v.includes(p)) } }); await save(); }} />}
        {tab === 'Assets' && <Assets />}
        {tab === 'Users' && <Users />}
        {tab === 'Database' && <Database />}
        {tab === 'Logs' && <Logs />}
      </>}</Card>
      </div>
    </div>
  );
}

function ListToggle({ all, on, save }: any) {
  return <div className="grid gap-1 sm:grid-cols-3">{all.map((x: string) => <Toggle key={x} label={x} on={on.includes(x)} onChange={v => save(v ? all.filter((a: string) => a === x || on.includes(a)) : on.filter((a: string) => a !== x)).catch((e: any) => alert(e.message))} />)}</div>;
}

function Assets() {
  const s = useApp();
  const [f, setF] = useState({ symbol: '', name: '', market_type: 'quotex_otc' });
  return <>
    <div className="mb-3 flex flex-wrap items-end gap-2">
      <input className="input !w-36" placeholder="SYMBOL" aria-label="symbol" value={f.symbol} onChange={e => setF({ ...f, symbol: e.target.value })} />
      <input className="input !w-48" placeholder="Display name" aria-label="name" value={f.name} onChange={e => setF({ ...f, name: e.target.value })} />
      <select className="input !w-40" aria-label="market type" value={f.market_type} onChange={e => setF({ ...f, market_type: e.target.value })}><option value="quotex_otc">Quotex OTC</option><option value="forex">Regular Forex</option><option value="demo">Demo</option></select>
      <Action done="Added" onClick={async () => { await api('/api/assets', { body: f }); s.reload(); }}>Add asset</Action>
    </div>
    <Table head={['ID', 'Name', 'Market', 'Enabled']} rows={s.assets.map(a => [a.id, a.name, a.market_type, <input type="checkbox" aria-label={'enable ' + a.id} checked={!!a.enabled} onChange={async e => { await api('/api/assets/toggle', { body: { id: a.id, enabled: e.target.checked } }); s.reload(); }} />])} />
  </>;
}

function Users() {
  const s = useApp();
  const q = useLoad(() => api('/api/admin/users'), []);
  const [f, setF] = useState({ email: '', password: '', role: 'viewer' });
  return <>
    {s.config.auth === 'local' ? <div className="mb-3 flex flex-wrap items-end gap-2">
      <input className="input !w-56" placeholder="email" aria-label="email" value={f.email} onChange={e => setF({ ...f, email: e.target.value })} />
      <input className="input !w-56" type="password" placeholder="password (12+)" aria-label="password" value={f.password} onChange={e => setF({ ...f, password: e.target.value })} />
      <select className="input !w-32" aria-label="role" value={f.role} onChange={e => setF({ ...f, role: e.target.value })}>{['viewer', 'analyst', 'admin'].map(r => <option key={r}>{r}</option>)}</select>
      <Action done="User created" onClick={async () => { await api('/api/admin/users', { body: f }); q.reload(); }}>Add user</Action>
    </div> : <p className="mb-3 text-sm text-dim">Create users in Supabase → Authentication, then set roles here.</p>}
    <State q={q} />{q.data && <Table head={['Email', 'Role', 'Created']} rows={q.data.map((u: any) => [u.email, <select className="input !w-32" aria-label={'role of ' + u.email} value={u.role} disabled={u.id === s.user.id} onChange={async e => { await api('/api/admin/users/role', { body: { id: u.id, role: e.target.value } }); q.reload(); }}>{['viewer', 'analyst', 'admin'].map(r => <option key={r}>{r}</option>)}</select>, when(u.created_at)])} />}
  </>;
}

function Database() {
  const q = useLoad(() => api('/api/admin/database'), []);
  return <>
    <State q={q} />{q.data && <Table head={['Table', 'Rows']} rows={Object.entries<any>(q.data.counts)} />}
    <div className="mt-3 flex flex-wrap items-center gap-3">
      <Action done="Downloaded" onClick={async () => { const d = await api('/api/admin/export'); const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([JSON.stringify(d)], { type: 'application/json' })); a.download = 'qai-backup.json'; a.click(); }}>Export backup (JSON)</Action>
      <label className="text-sm">Restore assets, settings, candles: <input type="file" accept=".json" onChange={async e => { const f = e.target.files?.[0]; if (!f) return; try { const d = JSON.parse(await f.text()); alert(JSON.stringify(await api('/api/admin/import', { body: { assets: d.assets, admin_settings: d.admin_settings, market_candles: d.market_candles } }))); q.reload(); } catch (err: any) { alert(err.message); } }} /></label>
    </div>
  </>;
}

function Logs() {
  const q = useLoad(() => api('/api/admin/logs'), []);
  return <><State q={q} />{q.data && <Table head={['Time', 'Action', 'Detail', 'User']} rows={q.data.map((l: any) => [when(l.created_at), l.action, l.detail, l.user_id || '—'])} />}</>;
}
