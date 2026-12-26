import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { LuActivity, LuChartCandlestick, LuChartLine, LuCpu, LuDatabase, LuFlaskConical, LuHistory, LuLayoutDashboard, LuLayers, LuLogOut, LuMenu, LuRadio, LuScanSearch, LuSettings, LuShield, LuSparkles, LuGauge } from 'react-icons/lu';
import { AppCtx, api, store } from './api';
import { Action, Banner } from './ui';
import { Analyzer, Dashboard, Indicators, LiveChart, MultiTimeframe, PatternScanner, Prediction } from './pages/market';
import { Backtesting, History, Performance, SignalCenter } from './pages/records';
import { Admin, DataSources, ModelSettings, UserSettings } from './pages/admin';

const PAGES: [string, string, any, React.FC][] = [
  ['dashboard', 'Dashboard', LuLayoutDashboard, Dashboard], ['chart', 'Live Candle Chart', LuChartCandlestick, LiveChart],
  ['prediction', 'Next Candle Prediction', LuSparkles, Prediction], ['analyzer', 'AI Market Analyzer', LuActivity, Analyzer],
  ['patterns', 'Candle Pattern Scanner', LuScanSearch, PatternScanner], ['indicators', 'Technical Indicators', LuChartLine, Indicators],
  ['timeframes', 'Multi-Timeframe', LuLayers, MultiTimeframe], ['signals', 'Signal Center', LuRadio, SignalCenter],
  ['history', 'Prediction History', LuHistory, History], ['backtest', 'Backtesting', LuFlaskConical, Backtesting],
  ['performance', 'Performance Analytics', LuGauge, Performance], ['model', 'AI Model Settings', LuCpu, ModelSettings],
  ['sources', 'Data Source Settings', LuDatabase, DataSources], ['settings', 'User Settings', LuSettings, UserSettings],
  ['admin', 'Admin Dashboard', LuShield, Admin],
];

function Login({ config, onDone }: any) {
  const [f, setF] = useState({ email: '', password: '' });
  const go = async () => { const r = await api('/api/auth/login', { body: f }); store.set('token', r.token); onDone(); };
  return (
    <form className="mx-auto mt-16 grid max-w-sm gap-3 rounded-xl border border-line bg-panel p-6" onSubmit={e => e.preventDefault()}>
      <h1 className="text-lg font-bold text-accent">{config.website.name}</h1>
      <input className="input" type="email" autoComplete="username" placeholder="Email" aria-label="Email" value={f.email} onChange={e => setF({ ...f, email: e.target.value })} />
      <input className="input" type="password" autoComplete="current-password" placeholder="Password" aria-label="Password" value={f.password} onChange={e => setF({ ...f, password: e.target.value })} onKeyDown={e => e.key === 'Enter' && go().catch(x => alert(x.message))} />
      <Action primary onClick={go}>Sign in</Action>
      {config.allow_registration && <Action done="Account created. Now sign in." onClick={() => api('/api/auth/register', { body: f })}>Create viewer account</Action>}
      <p className="text-xs text-dim">{config.website.notice}</p>
    </form>
  );
}

function Root() {
  const [config, setConfig] = useState<any>(null);
  const [user, setUser] = useState<any>(null);
  const [assets, setAssets] = useState<any[]>([]);
  const [asset, setAsset] = useState<string>(store.get('asset', 'DEMO-EURUSD:demo'));
  const [timeframe, setTimeframe] = useState<string>(store.get('timeframe', '1m'));
  const [page, setPage] = useState(location.hash.slice(2) || 'dashboard');
  const [menu, setMenu] = useState(false);
  const [error, setError] = useState('');

  const load = async () => {
    try {
      const c = await api('/api/config');
      setConfig(c); setError('');
      document.title = c.website.name;
      document.documentElement.style.setProperty('--color-accent', c.website.accent);
      if (store.get('token', '')) { const me = await api('/api/auth/me'); setAssets(await api('/api/assets')); setUser(me); }
    } catch (e: any) { setError(e.message); }
  };
  useEffect(() => { load(); const f = () => { setPage(location.hash.slice(2) || 'dashboard'); setMenu(false); }; addEventListener('hashchange', f); return () => removeEventListener('hashchange', f); }, []);

  if (!config) return <div className="p-8">{error ? <><Banner kind="error">{error}</Banner><button className="btn" onClick={load}>Retry</button></> : 'Loading…'}</div>;
  if (!user) return <><div className="mx-auto max-w-sm pt-4"><Banner kind="error">{error}</Banner></div><Login config={config} onDone={load} /></>;

  const usable = assets.filter(a => a.enabled);
  const current = usable.some(a => a.id === asset) ? asset : usable[0]?.id;
  const tf = config.timeframes.includes(timeframe) ? timeframe : config.timeframes[0];
  const found = PAGES.find(p => p[0] === page) || PAGES[0];
  const Page = found[3];
  const ctx = { asset: current, timeframe: tf, assets, config, user, reload: load,
    setAsset: (a: string) => { setAsset(a); store.set('asset', a); }, setTimeframe: (t: string) => { setTimeframe(t); store.set('timeframe', t); } };
  return (
    <AppCtx.Provider value={ctx}>
      <div className="flex min-h-screen">
        <nav className={(menu ? 'fixed inset-y-0 left-0 z-20 ' : 'hidden ') + 'w-60 shrink-0 overflow-y-auto border-r border-line bg-panel p-3 lg:static lg:block'}>
          <div className="mb-3 px-2 text-sm font-bold text-accent">{config.website.name}</div>
          {PAGES.filter(p => p[0] !== 'admin' || user.role === 'admin').map(([id, label, Icon]) => (
            <a key={id} href={'#/' + id} onClick={() => setMenu(false)} className={'flex items-center gap-2 rounded-lg px-2 py-2 text-sm ' + (id === found[0] ? 'bg-line text-accent' : 'text-dim hover:text-white')}><Icon />{label}</a>
          ))}
          <button className="mt-2 flex w-full items-center gap-2 px-2 py-2 text-sm text-dim" onClick={() => { store.set('token', ''); location.reload(); }}><LuLogOut />Sign out</button>
        </nav>
        {menu && <button aria-label="Close menu" className="fixed inset-0 z-10 bg-black/60 lg:hidden" onClick={() => setMenu(false)} />}
        <div className="min-w-0 flex-1">
          <header className="sticky top-0 z-[5] flex flex-wrap items-center gap-2 border-b border-line bg-ink/95 p-3">
            <button aria-label="Menu" className="btn !p-2 lg:hidden" onClick={() => setMenu(true)}><LuMenu /></button>
            <h1 className="mr-auto font-semibold">{found[1]}</h1>
            <select className="input !w-auto max-w-[55vw]" aria-label="Asset" value={current} onChange={e => ctx.setAsset(e.target.value)}>{usable.map(a => <option key={a.id} value={a.id}>{a.name} [{a.market_type}]</option>)}</select>
            <select className="input !w-auto" aria-label="Timeframe" value={tf} onChange={e => ctx.setTimeframe(e.target.value)}>{config.timeframes.map((t: string) => <option key={t}>{t}</option>)}</select>
          </header>
          <main className="p-3 sm:p-4"><Banner kind="error">{error}</Banner><Page key={found[0]} />
            <p className="mt-4 text-center text-xs text-dim">{config.website.notice}</p></main>
        </div>
      </div>
    </AppCtx.Provider>
  );
}

createRoot(document.getElementById('root')!).render(<Root />);
