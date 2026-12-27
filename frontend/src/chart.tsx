import React, { useEffect, useRef, useState } from 'react';
import { LuChevronLeft, LuChevronRight, LuZoomIn, LuZoomOut } from 'react-icons/lu';
import { pct, when } from './ui';

export const OVERLAYS: Record<string, string> = { ema9: '#38bdf8', ema21: '#f59e0b', ema50: '#a78bfa', ema200: '#f472b6', sma: '#94a3b8', bb_upper: '#475569', bb_lower: '#475569', vwap: '#2dd4bf' };
export const GROUPS: Record<string, string[]> = { ema: ['ema'], sma: ['sma'], bollinger: ['bb_'], vwap: ['vwap'], rsi: ['rsi'], macd: ['macd'], stochastic: ['stoch'], adx: ['adx', 'plus_di', 'minus_di'], atr: ['atr'] };
const UP = '#22c55e', DOWN = '#ef4444', DIM = '#8393ad';
const PANE = ['rsi', 'macd', 'stochastic', 'adx', 'atr'];

/** Real candles only, on a price scale. The prediction sits in a separate schematic zone with no price values. */
export default function CandleChart({ candles, ind, patterns = [], prediction, enabled }: { candles: any[]; ind?: any; patterns?: any[]; prediction?: any; enabled: string[] }) {
  const box = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(600);
  const [count, setCount] = useState(60);
  const [offset, setOffset] = useState(0);
  const [hover, setHover] = useState<number | null>(null);
  const drag = useRef<{ x: number; o: number } | null>(null);
  useEffect(() => {
    const o = new ResizeObserver(e => setW(Math.max(300, e[0].contentRect.width)));
    o.observe(box.current!);
    return () => o.disconnect();
  }, []);
  const maxOffset = Math.max(0, candles.length - count);
  const off = Math.min(offset, maxOffset);
  const view = candles.slice(Math.max(0, candles.length - count - off), candles.length - off);
  const ghost = off === 0 && prediction?.target_time ? 110 : 0;
  const H = 320, axis = 58, plot = w - axis - ghost, step = plot / Math.max(view.length, 1);
  const index = new Map<number, number>((ind?.time || []).map((t: number, i: number) => [t, i]));
  const val = (key: string, t: number): number | null => { const i = index.get(t); return i == null ? null : ind.series[key]?.[i] ?? null; };
  const shown = Object.keys(ind?.series || {}).filter(k => enabled.some(g => GROUPS[g]?.some(p => k.startsWith(p))));
  const overlays = shown.filter(k => k in OVERLAYS || k.startsWith('ema'));
  const lo = Math.min(...view.map(c => c.low)), hi = Math.max(...view.map(c => c.high)), pad = (hi - lo) * 0.08 || 0.001;
  const Y = (v: number) => 10 + ((hi + pad - v) / (hi - lo + 2 * pad)) * (H - 30);
  const X = (i: number) => i * step + step / 2;
  const line = (key: string, y: (v: number) => number) => view.map((c, i) => { const v = val(key, c.time); return v == null ? '' : `${X(i)},${y(v)}`; }).filter(Boolean).join(' ');
  const h = hover != null ? view[hover] : view[view.length - 1];
  const p = prediction?.probability_up;
  if (!candles.length) return <div ref={box} className="p-6 text-sm text-dim">No candles stored. Import a CSV on the Data Source Settings page.</div>;
  const ghostCandle = (up: boolean, y: number, prob: number | null) => {
    const color = up ? UP : DOWN, strong = prediction.category !== 'WAIT' && prediction.direction === (up ? 'BULLISH' : 'BEARISH');
    const x = plot + 38;
    return (
      <g opacity={prediction.category === 'WAIT' || strong ? 1 : 0.45}>
        <line x1={x} x2={x} y1={y} y2={y + 70} stroke={color} strokeDasharray="3 3" />
        <rect x={x - 11} y={y + 14} width="22" height="42" fill={color} fillOpacity={strong ? 0.3 : 0.06} stroke={color} strokeWidth="1.5" strokeDasharray="4 3" />
        <path d={up ? `M${x + 24} ${y + 52}v-28m-6 8l6-8 6 8` : `M${x + 24} ${y + 20}v28m-6 -8l6 8 6-8`} fill="none" stroke={color} strokeWidth="2" />
        <text x={x + 18} y={y + 68} fontSize="12" fontWeight="700" fill={color}>{prob == null ? '?' : pct(prob, 0)}</text>
      </g>
    );
  };
  return (
    <div ref={box}>
      <div className="mb-2 flex flex-wrap items-center gap-2 text-xs text-dim">
        <button aria-label="Older" className="btn !p-1.5" onClick={() => setOffset(Math.min(maxOffset, off + Math.ceil(count / 3)))}><LuChevronLeft /></button>
        <button aria-label="Newer" className="btn !p-1.5" onClick={() => setOffset(Math.max(0, off - Math.ceil(count / 3)))}><LuChevronRight /></button>
        <button aria-label="Zoom in" className="btn !p-1.5" onClick={() => setCount(Math.max(20, Math.round(count / 1.5)))}><LuZoomIn /></button>
        <button aria-label="Zoom out" className="btn !p-1.5" onClick={() => setCount(Math.min(300, Math.round(count * 1.5)))}><LuZoomOut /></button>
        {h && <span>{when(h.time)} · O {h.open.toFixed(5)} H {h.high.toFixed(5)} L {h.low.toFixed(5)} <b className={h.close >= h.open ? 'text-up' : 'text-down'}>C {h.close.toFixed(5)}</b></span>}
      </div>
      <svg width={w} height={H} className="touch-pan-y select-none"
        onPointerDown={e => { drag.current = { x: e.clientX, o: off }; }}
        onPointerUp={() => { drag.current = null; }} onPointerLeave={() => { drag.current = null; setHover(null); }}
        onPointerMove={e => {
          const r = e.currentTarget.getBoundingClientRect(), i = Math.floor((e.clientX - r.left) / step);
          setHover(i >= 0 && i < view.length ? i : null);
          if (drag.current) setOffset(Math.max(0, Math.min(maxOffset, drag.current.o + Math.round((e.clientX - drag.current.x) / step))));
        }}>
        {[0, .25, .5, .75, 1].map(f => { const v = lo + f * (hi - lo); return <g key={f}><line x1="0" x2={plot} y1={Y(v)} y2={Y(v)} stroke="#1f2a3d" /><text x={w - axis + 4} y={Y(v) + 3} fontSize="10" fill={DIM}>{v.toFixed(5)}</text></g>; })}
        {view.map((c, i) => { const color = c.close >= c.open ? UP : DOWN; return (
          <g key={c.time}><line x1={X(i)} x2={X(i)} y1={Y(c.high)} y2={Y(c.low)} stroke={color} />
            <rect x={X(i) - step * .35} width={Math.max(1, step * .7)} y={Y(Math.max(c.open, c.close))} height={Math.max(1, Math.abs(Y(c.open) - Y(c.close)))} fill={color} /></g>); })}
        {overlays.map(k => <polyline key={k} fill="none" stroke={OVERLAYS[k] || '#e2e8f0'} strokeWidth="1.2" points={line(k, Y)} />)}
        {view.map((c, i) => { const f = patterns.filter(x => x.time === c.time); return f.length ? (
          <circle key={c.time} cx={X(i)} cy={f[0].bias > 0 ? Y(c.low) + 8 : Y(c.high) - 8} r="3" fill={f[0].bias > 0 ? UP : f[0].bias < 0 ? DOWN : '#f59e0b'}><title>{f.map(x => x.name).join(', ')}</title></circle>) : null; })}
        {(plot < 320 ? [0, view.length - 1] : [0, Math.floor(view.length / 2), view.length - 1]).map(i => view[i] && <text key={i} x={X(i)} y={H - 4} fontSize="10" fill={DIM} textAnchor={i === 0 ? 'start' : i === view.length - 1 ? 'end' : 'middle'}>{when(view[i].time)}</text>)}
        {ghost > 0 && <g data-testid="prediction-zone">
          <line x1={w - ghost + 2} x2={w - ghost + 2} y1="0" y2={H} stroke="var(--color-accent)" strokeDasharray="2 4" />
          <rect x={w - ghost + 3} y="0" width={ghost - 3} height={H} fill="#0b1120" />
          <g transform={`translate(${w - ghost - plot} 0)`}>
            <text x={plot + 55} y="14" fontSize="10" textAnchor="middle" fill="var(--color-accent)">ILLUSTRATION</text>
            {ghostCandle(true, 28, p)}{ghostCandle(false, 122, p == null ? null : 1 - p)}
            <text x={plot + 55} y="228" fontSize="12" fontWeight="700" textAnchor="middle" fill={prediction.category === 'WAIT' ? '#f59e0b' : prediction.direction === 'BULLISH' ? UP : DOWN}>{prediction.category === 'WAIT' ? 'WAIT' : prediction.direction}</text>
            <text x={plot + 55} y="244" fontSize="9" textAnchor="middle" fill={DIM}>{prediction.provisional ? 'provisional' : prediction.mode}</text>
            <text x={plot + 55} y="262" fontSize="9" textAnchor="middle" fill={DIM}>target candle</text>
            <text x={plot + 55} y="274" fontSize="9" textAnchor="middle" fill={DIM}>{when(prediction.target_time)}</text>
          </g>
        </g>}
      </svg>
      {PANE.filter(g => enabled.includes(g)).map(g => {
        const keys = shown.filter(k => GROUPS[g].some(pre => k.startsWith(pre)));
        const all = keys.flatMap(k => view.map(c => val(k, c.time))).filter(v => v != null) as number[];
        if (!all.length) return null;
        const fixed = g === 'rsi' || g === 'stochastic';
        const a = fixed ? 0 : Math.min(...all), b = fixed ? 100 : Math.max(...all);
        const y = (v: number) => 66 - ((v - a) / (b - a || 1)) * 56;
        return (
          <svg key={g} width={w} height="70" className="border-t border-line">
            <text x="4" y="11" fontSize="10" fill={DIM}>{g.toUpperCase()} {keys.map(k => `${k} ${(val(k, view[view.length - 1].time) ?? 0).toPrecision(4)}`).join('  ')}</text>
            {g === 'macd' && view.map((c, i) => { const v = val('macd_hist', c.time); return v == null ? null : <rect key={c.time} x={X(i) - step * .3} width={Math.max(1, step * .6)} y={Math.min(y(v), y(0))} height={Math.abs(y(v) - y(0))} fill={v >= 0 ? UP : DOWN} opacity=".5" />; })}
            {keys.filter(k => k !== 'macd_hist').map((k, i) => <polyline key={k} fill="none" stroke={['#38bdf8', '#f59e0b', '#a78bfa'][i % 3]} points={line(k, y)} />)}
          </svg>
        );
      })}
    </div>
  );
}
