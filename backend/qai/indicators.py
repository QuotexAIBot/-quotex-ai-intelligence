"""Technical indicators. Every function is causal: value i depends only on rows <= i."""
import numpy as np
import pandas as pd

DEFAULTS = {
    "rsi": {"period": 14}, "macd": {"fast": 12, "slow": 26, "signal": 9},
    "ema": {"periods": [9, 21, 50, 200]}, "sma": {"period": 20},
    "bollinger": {"period": 20, "std": 2.0}, "stochastic": {"k": 14, "d": 3, "smooth": 3},
    "adx": {"period": 14}, "atr": {"period": 14}, "vwap": {},
}


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n).mean()


def _seeded(s: pd.Series, n: int, alpha: float) -> pd.Series:
    """Recursive average seeded with the SMA of the first n valid values."""
    out = np.full(len(s), np.nan)
    v = s.to_numpy(float)
    valid = np.flatnonzero(~np.isnan(v))
    if len(valid) >= n:
        i = valid[n - 1]
        out[i] = v[valid[:n]].mean()
        for j in range(i + 1, len(v)):
            out[j] = out[j - 1] if np.isnan(v[j]) else out[j - 1] + alpha * (v[j] - out[j - 1])
    return pd.Series(out, index=s.index)


def ema(s: pd.Series, n: int) -> pd.Series:
    return _seeded(s, n, 2 / (n + 1))


def wilder(s: pd.Series, n: int) -> pd.Series:
    return _seeded(s, n, 1 / n)


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    d = close.diff()
    gain, loss = wilder(d.clip(lower=0), period), wilder((-d).clip(lower=0), period)
    total = gain + loss
    out = 100 * gain / total.replace(0, np.nan)
    return out.mask(total == 0, 50.0)


def macd(close: pd.Series, fast=12, slow=26, signal=9):
    line = ema(close, fast) - ema(close, slow)
    sig = ema(line, signal)
    return line, sig, line - sig


def true_range(df: pd.DataFrame) -> pd.Series:
    pc = df.close.shift()
    return pd.concat([df.high - df.low, (df.high - pc).abs(), (df.low - pc).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    return wilder(true_range(df), period)


def adx(df: pd.DataFrame, period: int = 14):
    up, dn = df.high.diff(), -df.low.diff()
    plus = up.where((up > dn) & (up > 0), 0.0).where(up.notna())
    minus = dn.where((dn > up) & (dn > 0), 0.0).where(dn.notna())
    tr = wilder(true_range(df).where(up.notna()), period).replace(0, np.nan)
    pdi, mdi = 100 * wilder(plus, period) / tr, 100 * wilder(minus, period) / tr
    total = pdi + mdi
    dx = (100 * (pdi - mdi).abs() / total.replace(0, np.nan)).mask(total == 0, 0.0)
    return wilder(dx, period), pdi, mdi


def bollinger(close: pd.Series, period=20, std=2.0):
    mid = sma(close, period)
    dev = close.rolling(period).std(ddof=0) * std
    return mid + dev, mid, mid - dev


def stochastic(df: pd.DataFrame, k=14, d=3, smooth=3):
    lo, hi = df.low.rolling(k).min(), df.high.rolling(k).max()
    rng = hi - lo
    raw = (100 * (df.close - lo) / rng.replace(0, np.nan)).mask(rng == 0, 50.0)
    kk = raw.rolling(smooth).mean()
    return kk, kk.rolling(d).mean()


def vwap(df: pd.DataFrame) -> pd.Series:
    """Daily (UTC) anchored VWAP. All-NaN when the source has no volume (e.g. OTC)."""
    vol = df.volume.fillna(0)
    day = df.time // 86400
    tp = (df.high + df.low + df.close) / 3
    return (tp * vol).groupby(day).cumsum() / vol.groupby(day).cumsum().replace(0, np.nan)


def compute_all(df: pd.DataFrame, cfg: dict | None = None) -> dict:
    c = {k: {**v, **((cfg or {}).get(k) or {})} for k, v in DEFAULTS.items()}
    out = {"rsi": rsi(df.close, **{"period": c["rsi"]["period"]})}
    m = c["macd"]
    out["macd"], out["macd_signal"], out["macd_hist"] = macd(df.close, m["fast"], m["slow"], m["signal"])
    for n in c["ema"]["periods"]:
        out[f"ema{n}"] = ema(df.close, n)
    out["sma"] = sma(df.close, c["sma"]["period"])
    out["bb_upper"], out["bb_mid"], out["bb_lower"] = bollinger(df.close, c["bollinger"]["period"], c["bollinger"]["std"])
    s = c["stochastic"]
    out["stoch_k"], out["stoch_d"] = stochastic(df, s["k"], s["d"], s["smooth"])
    out["adx"], out["plus_di"], out["minus_di"] = adx(df, c["adx"]["period"])
    out["atr"] = atr(df, c["atr"]["period"])
    out["vwap"] = vwap(df)
    return out


def confirmations(df: pd.DataFrame, ind: dict) -> list[dict]:
    """Rule-based reading of the last completed candle."""
    close = float(df.close.iloc[-1])

    def last(k):
        s = ind.get(k)
        v = s.iloc[-1] if s is not None else np.nan
        return None if pd.isna(v) else float(v)

    res = []

    def add(name, bias, note):
        res.append({"name": name, "bias": bias, "note": note})

    side = lambda x: "bullish" if x > 0 else "bearish" if x < 0 else "neutral"
    if (r := last("rsi")) is not None:
        add("RSI", "bearish" if r > 70 else "bullish" if r < 30 else side(r - 50),
            f"{r:.1f}" + (" overbought" if r > 70 else " oversold" if r < 30 else ""))
    if (h := last("macd_hist")) is not None:
        add("MACD", side(h), "histogram above zero" if h > 0 else "histogram below zero")
    emas = sorted((int(k[3:]), k) for k in ind if k.startswith("ema"))
    if len(emas) >= 2 and last(emas[0][1]) is not None and last(emas[1][1]) is not None:
        add("EMA", side(last(emas[0][1]) - last(emas[1][1])), f"EMA{emas[0][0]} vs EMA{emas[1][0]}")
    for n, k in emas[2:]:
        if (v := last(k)) is not None:
            add(f"EMA{n}", side(close - v), f"price {'above' if close > v else 'below'} EMA{n}")
    if (v := last("sma")) is not None:
        add("SMA", side(close - v), "price vs SMA")
    if (u := last("bb_upper")) is not None:
        lo = last("bb_lower")
        add("Bollinger", "bearish" if close >= u else "bullish" if close <= lo else "neutral",
            "at upper band" if close >= u else "at lower band" if close <= lo else "inside bands")
    if (k := last("stoch_k")) is not None and (d := last("stoch_d")) is not None:
        add("Stochastic", "bearish" if k > 80 else "bullish" if k < 20 else side(k - d), f"%K {k:.1f} / %D {d:.1f}")
    if (a := last("adx")) is not None:
        add("ADX", side(last("plus_di") - last("minus_di")) if a >= 20 else "neutral",
            f"{a:.1f} ({'trending' if a >= 20 else 'weak trend'})")
    if (v := last("vwap")) is not None:
        add("VWAP", side(close - v), "price vs VWAP")
    return res


def market_state(df: pd.DataFrame, ind: dict) -> dict:
    a = atr(df)
    med = a.tail(100).median()
    cur = a.iloc[-1]
    vol = "unknown" if pd.isna(cur) or not med else "high" if cur > 1.5 * med else "low" if cur < 0.6 * med else "normal"
    e21, e50 = ema(df.close, 21).iloc[-1], ema(df.close, 50).iloc[-1]
    c = df.close.iloc[-1]
    trend = "unknown" if pd.isna(e50) else "uptrend" if c > e21 > e50 else "downtrend" if c < e21 < e50 else "sideways"
    hi, lo = df.high, df.low
    structure = "unknown"
    if len(df) >= 20:
        h1, h2 = hi.iloc[-20:-10].max(), hi.iloc[-10:].max()
        l1, l2 = lo.iloc[-20:-10].min(), lo.iloc[-10:].min()
        structure = ("higher highs and higher lows" if h2 > h1 and l2 > l1 else
                     "lower highs and lower lows" if h2 < h1 and l2 < l1 else "mixed / range")
    windows = {}
    for n in (3, 5, 10, 20):
        if len(df) >= n:
            w = df.tail(n)
            windows[str(n)] = {"bullish": int((w.close > w.open).sum()), "bearish": int((w.close < w.open).sum()),
                               "change_pct": float((w.close.iloc[-1] / w.open.iloc[0] - 1) * 100)}
    return {"trend": trend, "volatility": vol, "structure": structure, "windows": windows}
