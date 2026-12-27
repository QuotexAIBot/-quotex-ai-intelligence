import React, { useState } from 'react';
import { api, can, useApp, useLoad } from '../api';
import { Action, Banner, Card, Lines, Stat, State, Table, pct, tone, when } from '../ui';

function Filters({ value, onChange }: any) {
  const s = useApp();
  const sel = (key: string, label: string, options: string[]) => <label className="text-xs text-dim">{label}<select className="input" value={value[key] || ''} onChange={e => onChange({ ...value, [key]: e.target.value })}><option value="">All</option>{options.map(o => <option key={o}>{o}</option>)}</select></label>;
  return (
    <div className="mb-3 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
      {sel('asset', 'Asset', s.assets.map(a => a.id))}
      {sel('timeframe', 'Timeframe', s.config.timeframes)}
      {sel('direction', 'Direction', ['BULLISH', 'BEARISH', 'WAIT'])}
      {sel('result', 'Result', ['correct', 'incorrect', 'pending', 'tie', 'no_signal'])}
      {['from', 'to'].map(k => <label key={k} className="text-xs text-dim">{k} date<input type="date" className="input" value={value[k] || ''} onChange={e => onChange({ ...value, [k]: e.target.value })} /></label>)}
    </div>
  );
}

function useHistory() {
  const [f, setF] = useState<any>({});
  const qs = new URLSearchParams(Object.entries(f).filter(([, v]) => v) as any).toString();
  const q = useLoad(() => api('/api/predictions/history?' + qs), [qs], 30);
  return { f, setF, q };
}

export function SignalCenter() {
  const { f, setF, q } = useHistory();
  return (
    <Card title="Signal center"><Filters value={f} onChange={setF} /><State q={q} />
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {q.data?.slice(0, 60).map((r: any) => { const d = r.details || {}; return (
          <article key={r.id} className="rounded-lg border border-line p-3 text-sm">
            <div className="flex justify-between gap-2"><b>{d.asset} · {r.timeframe}</b><b className={tone(r.category)}>{r.category}</b></div>
            <div className="text-xs text-dim">{d.market_type} · {r.data_source} · {r.mode}</div>
            <dl className="mt-2 grid grid-cols-2 gap-x-2">{[['Signal', when(r.created_at)], ['Target', when(r.target_time)], ['Bullish', pct(r.probability_up)], ['Bearish', pct(r.probability_up == null ? null : 1 - r.probability_up)],
              ['Confidence', pct(r.confidence)], ['Pattern', d.patterns?.join(', ') || 'none'], ['RSI', d.rsi ?? '—'], ['MACD', d.macd_status], ['EMA', d.ema_status], ['Trend', d.trend], ['Volatility', d.volatility], ['Result', r.result]]
              .map(([k, v]) => <React.Fragment key={k as string}><dt className="text-dim">{k}</dt><dd className="truncate">{v}</dd></React.Fragment>)}</dl>
            <details className="mt-1"><summary className="cursor-pointer text-dim">Explanation</summary><p>{d.explanation}</p></details>
          </article>); })}
      </div>
      {q.data && !q.data.length && <p className="text-sm text-dim">No signals match.</p>}
    </Card>
  );
}

export function History() {
  const { f, setF, q } = useHistory();
  return (
    <Card title="Prediction history (permanent)"><Filters value={f} onChange={setF} /><State q={q} />
      {q.data && <><Table head={['Predicted at', 'Target', 'Asset', 'TF', 'Prediction', 'P(up)', 'Actual', 'Result', 'Mode', 'Model', 'Source']}
        rows={q.data.map((r: any) => [when(r.created_at), when(r.target_time), r.asset_id, r.timeframe, <span className={tone(r.category)}>{r.category}</span>, pct(r.probability_up),
          <span className={tone(r.actual_direction)}>{r.actual_direction || '—'}</span>, <span className={tone(r.result)}>{r.result}</span>, r.mode, r.model_version, r.data_source])} />
        <button className="btn mt-3" disabled={!q.data.length} onClick={() => {
          const keys = ['id', 'created_at', 'target_time', 'asset_id', 'timeframe', 'category', 'probability_up', 'actual_direction', 'result', 'mode', 'model_version', 'data_source'];
          const a = document.createElement('a');
          a.href = URL.createObjectURL(new Blob([[keys.join(','), ...q.data.map((r: any) => keys.map(k => r[k] ?? '').join(','))].join('\n')], { type: 'text/csv' }));
          a.download = 'predictions.csv'; a.click();
        }}>Export CSV</button></>}
    </Card>
  );
}

function Metrics({ title, m }: any) {
  return (
    <Card title={title}>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <Stat label="Overall accuracy" value={pct(m.accuracy)} /><Stat label="99% lower bound" value={pct(m.accuracy_ci_low)} /><Stat label="Coverage" value={pct(m.coverage)} />
        <Stat label="Signals / samples" value={`${m.signals} / ${m.samples}`} /><Stat label="Brier score" value={m.brier} /><Stat label="Brier of no-skill" value={m.brier_baseline} />
      </div>
      <Table head={['', 'Accuracy', 'Precision', 'Recall', 'F1']} rows={['bullish', 'bearish'].map(k => [k, pct(m[k].accuracy), pct(m[k].precision), pct(m[k].recall), pct(m[k].f1)])} />
      <h3 className="mt-3 text-xs text-dim">Confusion matrix</h3>
      <Table head={['', 'Actual up', 'Actual down']} rows={[['Predicted up', m.confusion.tp, m.confusion.fp], ['Predicted down', m.confusion.fn, m.confusion.tn]]} />
    </Card>
  );
}

export function Backtesting() {
  const s = useApp();
  const [algo, setAlgo] = useState('random_forest');
  const [payout, setPayout] = useState('');
  const [res, setRes] = useState<any>(null);
  const [replay, setReplay] = useState(20);
  const saved = useLoad(() => api('/api/backtesting'), []);
  const r = res;
  return (
    <div className="grid gap-4">
      <Card title={`Walk-forward backtest: ${s.asset} ${s.timeframe}`}>
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-xs text-dim">Algorithm<select className="input" value={algo} onChange={e => setAlgo(e.target.value)}><option value="random_forest">Random Forest</option><option value="gradient_boosting">Gradient Boosting</option></select></label>
          <label className="text-xs text-dim">Payout (optional, e.g. 0.8)<input className="input" inputMode="decimal" value={payout} onChange={e => setPayout(e.target.value)} /></label>
          <Action primary disabled={!can(s.user, 'analyst')} onClick={async () => { setRes(await api('/api/backtesting', { body: { asset: s.asset, timeframe: s.timeframe, algorithm: algo, ...(payout ? { payout: Number(payout) } : {}) } })); setReplay(20); saved.reload(); }}>Run backtest</Action>
        </div>
        <p className="mt-2 text-xs text-dim">Each prediction comes from a model trained only on earlier candles. Accuracy is not profit.</p>
      </Card>
      {r && <>
        <div className="grid gap-4 lg:grid-cols-2"><Metrics title="All next-candle predictions" m={r.all_predictions} /><Metrics title={`Signals only (above ${pct(r.signal_threshold, 0)})`} m={r.signals_only} /></div>
        <Card title="Calibration curve (predicted vs actual up)"><Lines diagonal min={0} max={1} points={r.all_predictions.calibration.map((b: any) => [b.predicted, b.actual])} /></Card>
        {r.simulation && <Card title="Hypothetical payout simulation"><div className="grid grid-cols-2 gap-3 sm:grid-cols-4"><Stat label="Trades" value={r.simulation.trades} /><Stat label="Wins / losses" value={`${r.simulation.wins} / ${r.simulation.losses}`} />
          <Stat label="Net units" value={r.simulation.net_units} className={r.simulation.net_units >= 0 ? 'text-up' : 'text-down'} /><Stat label="Break-even accuracy" value={pct(r.simulation.break_even_accuracy)} /></div><p className="mt-2 text-xs text-warn">{r.simulation.note}</p></Card>}
        <Card title="Performance by pattern"><Table head={['Pattern', 'Samples', 'Model accuracy']} rows={r.by_pattern.map((p: any) => [p.pattern, p.n, pct(p.accuracy)])} /></Card>
        <Card title="Historical replay"><Table head={['Target candle', 'P(up)', 'Actual', 'Hit']} rows={r.replay.slice(0, replay).map((x: any) => [when(x.target_time), pct(x.p_up), x.actual_up ? 'up' : 'down', (x.p_up > .5) === !!x.actual_up ? '✓' : '✗'])} />
          <button className="btn mt-2" disabled={replay >= r.replay.length} onClick={() => setReplay(replay + 20)}>Step forward</button></Card>
      </>}
      <Card title="Saved runs: performance by asset and timeframe"><State q={saved} />{saved.data && <Table head={['Run', 'Asset', 'TF', 'Algorithm', 'Accuracy', 'Brier', 'Source', '']}
        rows={saved.data.map((b: any) => [when(b.created_at), b.asset_id, b.timeframe, b.params.algorithm, pct(b.results.all_predictions.accuracy), b.results.all_predictions.brier, b.results.data_source,
          <button className="btn !py-0.5" onClick={() => { setRes(b.results); scrollTo(0, 0); }}>View</button>])} />}</Card>
    </div>
  );
}

export function Performance() {
  const q = useLoad(() => api('/api/predictions/outcomes'), [], 60);
  const d = q.data;
  const table = (title: string, rows: any[]) => <Card title={title}><Table head={['Name', 'Saved', 'Scored', 'Correct', 'Accuracy']} rows={rows.map(r => [r.name, r.predictions, r.scored, r.correct, pct(r.accuracy)])} /></Card>;
  return (
    <div className="grid gap-4"><State q={q} />{d && <>
      {d.overall.scored < 200 && <Banner>Only {d.overall.scored} scored live signals. Fewer than a few hundred is too little to judge skill.</Banner>}
      <Card title="All predictions (including WAIT)"><div className="grid grid-cols-2 gap-3 sm:grid-cols-5"><Stat label="Accuracy" value={pct(d.overall.accuracy)} /><Stat label="Scored" value={d.overall.scored} /><Stat label="Correct" value={d.overall.correct} /><Stat label="Ties" value={d.overall.ties} /><Stat label="WAIT" value={d.overall.waits} /></div></Card>
      <Card title="Actionable BUY / SELL signals only (WAIT excluded)"><div className="grid grid-cols-2 gap-3 sm:grid-cols-4"><Stat label="Signal accuracy" value={pct(d.signals_only.accuracy)} /><Stat label="Scored signals" value={d.signals_only.signals} /><Stat label="Correct" value={d.signals_only.correct} /><Stat label="Incorrect" value={d.signals_only.incorrect} /></div><div className="mt-3 grid gap-3 md:grid-cols-2">{table('Bullish signals', [{name:'BULLISH', ...d.signals_only.bullish}])}{table('Bearish signals', [{name:'BEARISH', ...d.signals_only.bearish}])}</div></Card>
      <Card title="Cumulative signal accuracy"><Lines min={0} max={1} points={d.timeline.map((t: any) => [t.time, t.accuracy])} /></Card>
      <div className="grid gap-4 lg:grid-cols-3">{table('By asset', d.by_asset)}{table('By timeframe', d.by_timeframe)}{table('By data source', d.by_source)}{table('By direction', d.by_direction)}{table('By pattern', d.by_pattern)}</div></>}
    </div>
  );
}
