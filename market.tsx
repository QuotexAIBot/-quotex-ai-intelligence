import React, { useState } from 'react';
import { api, can, query, store, useApp, useLoad } from '../api';
import CandleChart, { GROUPS, OVERLAYS } from '../chart';
import { Action, Banner, Card, Stat, State, Table, Toggle, pct, tone, when } from '../ui';

const DEFAULT_ON = ['ema', 'bollinger', 'rsi', 'macd'];
function useEnabled() {
  const [on, set] = useState<string[]>(() => store.get('indicators', DEFAULT_ON));
  return [on, (g: string, v: boolean) => { const n = v ? [...on, g] : on.filter(x => x !== g); store.set('indicators', n); set(n); }] as const;
}

/** Analysts save a real prediction; viewers read the latest saved one. */
function usePrediction() {
  const s = useApp();
  return useLoad(async () => {
    if (can(s.user, 'analyst')) return api('/api/predictions/next-candle', { body: { asset: s.asset, timeframe: s.timeframe } });
    const h = await api('/api/predictions/history?' + query(s));
    return h[0] ? { ...h[0], ...h[0].details, probability_down: h[0].probability_up == null ? null : 1 - h[0].probability_up, prediction_id: h[0].id } : {};
  }, [s.asset, s.timeframe], store.get('refresh', 15));
}

function useMarket() {
  const s = useApp(), every = store.get('refresh', 15);
  const c = useLoad(() => api('/api/candles?limit=600&' + query(s)), [s.asset, s.timeframe], every);
  const ind = useLoad(() => api('/api/indicators/analyze?' + query(s)), [s.asset, s.timeframe], every);
  const pat = useLoad(() => api('/api/patterns/analyze?' + query(s)), [s.asset, s.timeframe], every);
  return { c, ind, pat };
}

const Source = ({ c }: any) => c ? <p className="mb-2 text-xs text-dim">Source: <b>{c.source}</b> · market: <b>{c.asset.market_type}</b> · data quality: <b className={c.quality.status === 'good' ? 'text-up' : 'text-warn'}>{c.quality.status}</b></p> : null;

export function PredictionPanel({ p }: { p: any }) {
  if (!p) return null;
  if (!p.category) return <p className="text-sm text-dim">No saved prediction for this asset and timeframe yet.</p>;
  return (
    <div>
      <Banner>{p.warning}</Banner>
      <div className={'text-3xl font-bold ' + tone(p.category)} data-testid="category">{p.category === 'WAIT' ? 'WAIT' : 'NEXT CANDLE ' + p.category}</div>
      <p className="mb-3 text-sm text-dim">{p.signal} · {p.provisional ? 'PROVISIONAL (forming candle, not saved)' : p.mode === 'live' ? 'live' : 'historical data, not actionable'}</p>
      <div className="mb-3 flex h-2 overflow-hidden rounded bg-line">{p.probability_up != null && <><div className="bg-up" style={{ width: pct(p.probability_up) }} /><div className="bg-down flex-1" /></>}</div>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label="Bullish probability" value={pct(p.probability_up)} className="text-up" />
        <Stat label="Bearish probability" value={pct(p.probability_down)} className="text-down" />
        <Stat label="Confidence" value={pct(p.confidence)} />
        <Stat label="Signal strength" value={p.strength == null ? '—' : p.strength + '/100'} />
        <Stat label="Target candle" value={when(p.target_time)} />
        <Stat label="Analysed at" value={when(p.analysis_time || p.created_at)} />
        <Stat label="Market trend" value={p.trend || '—'} />
        <Stat label="Data source" value={p.data_source || '—'} />
      </div>
      <p className="mt-3 text-sm">{p.explanation}</p>
      <p className="mt-2 text-sm text-dim">Patterns: {p.patterns?.join(', ') || 'none'}</p>
    </div>
  );
}

export function Dashboard() {
  const s = useApp(), p = usePrediction(), { c } = useMarket();
  const perf = useLoad(() => api('/api/predictions/outcomes'), []);
  const o = perf.data?.overall;
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <Card title="Next candle" className="lg:col-span-2"><State q={p} /><PredictionPanel p={p.data} /></Card>
      <div className="grid content-start gap-4">
        <Card title="Live track record"><State q={perf} />{o && <div className="grid grid-cols-2 gap-3">
          <Stat label="Directional accuracy" value={pct(o.accuracy)} /><Stat label="Scored signals" value={o.scored} />
          <Stat label="Predictions saved" value={o.predictions} /><Stat label="WAIT" value={o.waits} /></div>}</Card>
        <Card title="Data source status"><State q={c} />{c.data && <><Source c={c.data} /><Stat label="Last closed candle" value={when(c.data.candles.at(-1)?.time)} /></>}
          <a className="btn mt-3" href="#/sources">Manage data</a></Card>
      </div>
    </div>
  );
}

export function LiveChart() {
  const { c, ind, pat } = useMarket(), p = usePrediction();
  const [on, toggle] = useEnabled();
  return (
    <Card title="Live candle chart"><State q={c} /><State q={p} /><Source c={c.data} />
      <div className="mb-2 flex flex-wrap gap-3">{Object.keys(GROUPS).map(g => <Toggle key={g} label={g.toUpperCase()} on={on.includes(g)} onChange={v => toggle(g, v)} />)}</div>
      {c.data && <CandleChart candles={c.data.candles} ind={ind.data} patterns={pat.data?.patterns} prediction={p.data} enabled={on} />}
    </Card>
  );
}

export function Prediction() {
  const s = useApp(), p = usePrediction(), { c, ind, pat } = useMarket();
  const [f, setF] = useState({ open: '', high: '', low: '', close: '' });
  const [prov, setProv] = useState<any>(null);
  const last = c.data?.candles.at(-1);
  const step: any = { '1m': 60, '5m': 300, '15m': 900, '30m': 1800, '1h': 3600 };
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="Next candle prediction"><State q={p} /><PredictionPanel p={p.data} />
        <div className="mt-3"><Action primary onClick={async () => { await p.reload(); }}>Analyse now</Action></div>
        <p className="mt-2 text-xs text-dim">The first saved prediction for a target candle is permanent. WAIT means the evidence is not good enough.</p></Card>
      <Card title="Chart"><State q={c} />{c.data && <CandleChart candles={c.data.candles} ind={ind.data} patterns={pat.data?.patterns} prediction={p.data} enabled={['ema']} />}</Card>
      {can(s.user, 'analyst') && <Card title="Provisional check with the forming candle" className="lg:col-span-2">
        <p className="mb-2 text-sm text-dim">Type the values of the candle that is still forming. This is labelled provisional and never saved.</p>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
          {Object.keys(f).map(k => <label key={k} className="text-xs text-dim">{k}<input className="input" inputMode="decimal" value={(f as any)[k]} onChange={e => setF({ ...f, [k]: e.target.value })} /></label>)}
          <div className="self-end"><Action disabled={!last} onClick={async () => setProv(await api('/api/predictions/next-candle', { body: { asset: s.asset, timeframe: s.timeframe, forming: { time: last.time + step[s.timeframe], ...f } } }))}>Run</Action></div>
        </div>
        {prov && <div className="mt-3 border-t border-line pt-3"><PredictionPanel p={prov} /></div>}
      </Card>}
    </div>
  );
}

export function Analyzer() {
  const { ind, pat, c } = useMarket();
  const m = ind.data?.market, l = pat.data?.last_candle;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <State q={ind} />
      {m && <Card title="Market structure"><Source c={c.data} /><div className="grid grid-cols-2 gap-3">
        <Stat label="Trend" value={m.trend} className={tone(m.trend)} /><Stat label="Volatility" value={m.volatility} /><Stat label="Structure" value={m.structure} /></div></Card>}
      {m && <Card title="Previous 3 / 5 / 10 / 20 candles"><Table head={['Window', 'Bullish', 'Bearish', 'Change']}
        rows={Object.entries<any>(m.windows).map(([k, w]) => [k, w.bullish, w.bearish, <span className={w.change_pct >= 0 ? 'text-up' : 'text-down'}>{w.change_pct.toFixed(3)}%</span>])} /></Card>}
      {l && <Card title="Last closed candle"><div className="grid grid-cols-2 gap-3">
        <Stat label="Body" value={l.body.toFixed(5)} /><Stat label="Body / range" value={pct(l.body_ratio, 0)} />
        <Stat label="Upper wick" value={l.upper_wick.toFixed(5)} /><Stat label="Lower wick" value={l.lower_wick.toFixed(5)} />
        <Stat label="Strength (vs 20 avg range)" value={l.strength} /><Stat label="Rejection" value={l.rejection} />
        <Stat label="Momentum (same colour run)" value={l.consecutive} /><Stat label="Direction" value={l.direction > 0 ? 'bullish' : l.direction < 0 ? 'bearish' : 'neutral'} /></div></Card>}
      {ind.data && <Card title="Confirmations"><Table head={['Check', 'Bias', 'Detail']} rows={ind.data.confirmations.map((x: any) => [x.name, <b className={tone(x.bias)}>{x.bias}</b>, x.note])} /></Card>}
    </div>
  );
}

export function PatternScanner() {
  const { pat, c } = useMarket();
  const [filter, setFilter] = useState('');
  const d = pat.data;
  return (
    <div className="grid gap-4">
      <Card title="Chart with detected patterns"><State q={c} />{c.data && <CandleChart candles={c.data.candles} patterns={d?.patterns} enabled={[]} />}</Card>
      <Card title="Detected in the last 200 candles"><State q={pat} />
        {d && <><select className="input mb-2 !w-auto" aria-label="Filter pattern" value={filter} onChange={e => setFilter(e.target.value)}><option value="">All {Object.keys(d.catalog).length} patterns</option>{Object.keys(d.catalog).map(n => <option key={n}>{n}</option>)}</select>
          <Table head={['Time', 'Pattern', 'Bias', 'Next candle confirmed']} rows={d.patterns.filter((p: any) => !filter || p.name === filter).slice(0, 100).map((p: any) => [when(p.time), p.name,
            <span className={p.bias > 0 ? 'text-up' : p.bias < 0 ? 'text-down' : 'text-warn'}>{p.bias > 0 ? 'bullish' : p.bias < 0 ? 'bearish' : 'neutral'}</span>, p.confirmed == null ? '—' : p.confirmed ? 'yes' : 'no'])} /></>}
      </Card>
    </div>
  );
}

export function Indicators() {
  const s = useApp(), [on, toggle] = useEnabled();
  const [params, setParams] = useState<Record<string, string>>(() => store.get('params', {}));
  const extra = Object.entries(params).filter(([, v]) => v).map(([k, v]) => `&${k}=${encodeURIComponent(v)}`).join('');
  const ind = useLoad(() => api('/api/indicators/analyze?' + query(s) + extra), [s.asset, s.timeframe, extra], store.get('refresh', 15));
  const c = useLoad(() => api('/api/candles?limit=600&' + query(s)), [s.asset, s.timeframe]);
  const [draft, setDraft] = useState(params);
  return (
    <div className="grid gap-4">
      <Card title="Enable and configure">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {Object.keys(GROUPS).map(g => <div key={g} className="rounded-lg border border-line p-2"><Toggle label={g.toUpperCase()} on={on.includes(g)} onChange={v => toggle(g, v)} />
            <div className="mt-1 flex flex-wrap gap-2">{Object.entries<any>(ind.data?.params?.[g] || {}).map(([p, v]) => <label key={p} className="text-xs text-dim">{p}
              <input className="input !w-28" value={draft[`${g}.${p}`] ?? String(v)} onChange={e => setDraft({ ...draft, [`${g}.${p}`]: e.target.value })} /></label>)}</div></div>)}
        </div>
        <div className="mt-3 flex gap-2"><button className="btn btn-primary" onClick={() => { store.set('params', draft); setParams(draft); }}>Apply parameters</button>
          <button className="btn" onClick={() => { store.set('params', {}); setParams({}); setDraft({}); }}>Reset</button></div>
        <p className="mt-2 text-xs text-dim">Parameters change what you see here. The AI model uses its own fixed features.</p>
      </Card>
      <Card title="Chart"><State q={ind} />{c.data && <CandleChart candles={c.data.candles} ind={ind.data} enabled={on} />}</Card>
      {ind.data?.latest && <Card title="Current values and confirmations"><div className="grid gap-4 lg:grid-cols-2">
        <Table head={['Indicator', 'Value']} rows={Object.entries<any>(ind.data.latest).map(([k, v]) => [<span style={{ color: OVERLAYS[k] }}>{k}</span>, v == null ? 'n/a' : v])} />
        <Table head={['Check', 'Bias', 'Detail']} rows={ind.data.confirmations.map((x: any) => [x.name, <b className={tone(x.bias)}>{x.bias}</b>, x.note])} /></div></Card>}
    </div>
  );
}

export function MultiTimeframe() {
  const s = useApp(), q = useLoad(() => api('/api/timeframes/analyze?' + query(s)), [s.asset, s.timeframe], 30);
  const d = q.data;
  return (
    <Card title="Multi-timeframe confirmation"><State q={q} />{d && <>
      <div className="mb-3 grid grid-cols-2 gap-3"><Stat label="Trend agreement" value={d.agreement} /><Stat label="Base timeframe" value={d.base} /></div>
      {d.agreement === 'conflicting' && <Banner>Conflicting signals: up on {d.up.join(', ')}, down on {d.down.join(', ')}.</Banner>}
      <Table head={['Timeframe', 'Role', 'Trend', 'Momentum', 'Model', 'P(up)']} rows={d.frames.map((f: any) => {
        const role = f.timeframe === d.base ? 'current' : d.higher.some((x: any) => x.timeframe === f.timeframe) ? 'higher trend' : d.lower.some((x: any) => x.timeframe === f.timeframe) ? 'lower momentum' : '—';
        return f.available ? [f.timeframe, role, <span className={tone(f.trend)}>{f.trend}</span>, <span className={tone(f.momentum)}>{f.momentum}</span>, <span className={tone(f.category)}>{f.category}</span>, pct(f.probability_up)]
          : [f.timeframe, role, <span className="text-dim">unavailable: {f.why}</span>, '', '', ''];
      })} />
      <p className="mt-2 text-xs text-dim">Only complete, closed candles are used. Higher timeframes are built from lower ones when every constituent candle exists.</p></>}
    </Card>
  );
}
