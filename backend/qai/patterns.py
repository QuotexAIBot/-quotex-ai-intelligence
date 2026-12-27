"""Candlestick recognition. A pattern is stamped on its LAST candle and uses no later data.
Definitions are mathematical conventions for 24h markets (gaps are not required)."""
import numpy as np
import pandas as pd

BIAS = {
    "Hammer": 1, "Inverted Hammer": 1, "Shooting Star": -1, "Hanging Man": -1,
    "Bullish Engulfing": 1, "Bearish Engulfing": -1, "Morning Star": 1, "Evening Star": -1,
    "Doji": 0, "Dragonfly Doji": 1, "Gravestone Doji": -1, "Long-legged Doji": 0,
    "Three White Soldiers": 1, "Three Black Crows": -1, "Piercing Pattern": 1, "Dark Cloud Cover": -1,
    "Tweezer Top": -1, "Tweezer Bottom": 1, "Bullish Harami": 1, "Bearish Harami": -1,
    "Bullish Marubozu": 1, "Bearish Marubozu": -1, "Spinning Top": 0,
    "Rising Three Methods": 1, "Falling Three Methods": -1, "Inside Bar": 0, "Outside Bar": 0,
}


def anatomy(df: pd.DataFrame) -> pd.DataFrame:
    rng = df.high - df.low
    safe = rng.replace(0, np.nan)
    a = pd.DataFrame(index=df.index)
    a["body"] = (df.close - df.open).abs()
    a["range"] = rng
    a["upper"] = df.high - df[["open", "close"]].max(axis=1)
    a["lower"] = df[["open", "close"]].min(axis=1) - df.low
    a["body_ratio"] = (a.body / safe).fillna(0)
    a["upper_ratio"] = (a.upper / safe).fillna(0)
    a["lower_ratio"] = (a.lower / safe).fillna(0)
    a["dir"] = np.sign(df.close - df.open)
    return a


def detect(df: pd.DataFrame) -> pd.DataFrame:
    """Boolean matrix (rows = candles, columns = pattern names)."""
    a = anatomy(df)
    o, h, l, c = df.open, df.high, df.low, df.close
    body, rng, br, ur, lr, d = a.body, a["range"], a.body_ratio, a.upper_ratio, a.lower_ratio, a["dir"]
    avg_body = body.rolling(10, min_periods=3).mean().shift()
    avg_rng = rng.rolling(10, min_periods=3).mean().shift()
    long_ = (body >= avg_body) & (br >= 0.5)
    small = body <= 0.5 * avg_body
    # Trend context: slope of closes over the 5 candles that END BEFORE this one.
    up_ctx = c.shift(1) > c.shift(6)
    dn_ctx = c.shift(1) < c.shift(6)
    real = rng > 0
    doji = real & (br <= 0.1)

    hammer_shape = real & (br > 0.1) & (br <= 0.35) & (a.lower >= 2 * body) & (ur <= 0.15)
    inv_shape = real & (br > 0.1) & (br <= 0.35) & (a.upper >= 2 * body) & (lr <= 0.15)
    bull, bear = d > 0, d < 0
    p = {}
    p["Hammer"] = hammer_shape & dn_ctx
    p["Hanging Man"] = hammer_shape & up_ctx
    p["Inverted Hammer"] = inv_shape & dn_ctx
    p["Shooting Star"] = inv_shape & up_ctx
    p["Doji"] = doji
    p["Dragonfly Doji"] = doji & (lr >= 0.65) & (ur <= 0.1)
    p["Gravestone Doji"] = doji & (ur >= 0.65) & (lr <= 0.1)
    p["Long-legged Doji"] = doji & (lr >= 0.3) & (ur >= 0.3) & (rng >= avg_rng)
    p["Bullish Marubozu"] = bull & (br >= 0.92) & (body >= avg_body)
    p["Bearish Marubozu"] = bear & (br >= 0.92) & (body >= avg_body)
    p["Spinning Top"] = (br > 0.1) & (br <= 0.35) & (ur >= 0.25) & (lr >= 0.25)

    o1, c1, h1, l1 = o.shift(1), c.shift(1), h.shift(1), l.shift(1)
    d1, b1 = d.shift(1), body.shift(1)
    long1 = long_.shift(1, fill_value=False)
    mid1 = (o1 + c1) / 2
    top, bot = np.maximum(o, c), np.minimum(o, c)
    top1, bot1 = np.maximum(o1, c1), np.minimum(o1, c1)
    engulf = (top >= top1) & (bot <= bot1) & (body > b1)
    inside_body = (top <= top1) & (bot >= bot1) & (body < b1)
    p["Bullish Engulfing"] = bull & (d1 < 0) & engulf
    p["Bearish Engulfing"] = bear & (d1 > 0) & engulf
    p["Bullish Harami"] = bull & (d1 < 0) & long1 & inside_body
    p["Bearish Harami"] = bear & (d1 > 0) & long1 & inside_body
    p["Piercing Pattern"] = bull & (d1 < 0) & long1 & (o <= c1) & (c > mid1) & (c < o1)
    p["Dark Cloud Cover"] = bear & (d1 > 0) & long1 & (o >= c1) & (c < mid1) & (c > o1)
    tol = 0.05 * avg_rng
    p["Tweezer Top"] = up_ctx & (d1 > 0) & bear & ((h - h1).abs() <= tol)
    p["Tweezer Bottom"] = dn_ctx & (d1 < 0) & bull & ((l - l1).abs() <= tol)
    p["Inside Bar"] = (h < h1) & (l > l1)
    p["Outside Bar"] = (h > h1) & (l < l1)

    long2 = long_.shift(2, fill_value=False)
    d2, o2, c2 = d.shift(2), o.shift(2), c.shift(2)
    small1 = small.shift(1, fill_value=False)
    p["Morning Star"] = (d2 < 0) & long2 & small1 & bull & (c > (o2 + c2) / 2) & (np.maximum(o1, c1) <= c2 + 0.3 * body.shift(2))
    p["Evening Star"] = (d2 > 0) & long2 & small1 & bear & (c < (o2 + c2) / 2) & (np.minimum(o1, c1) >= c2 - 0.3 * body.shift(2))
    strong = br >= 0.55
    s1, s2 = strong.shift(1, fill_value=False), strong.shift(2, fill_value=False)
    p["Three White Soldiers"] = (bull & (d1 > 0) & (d2 > 0) & strong & s1 & s2 & (c > c1) & (c1 > c2)
                                 & (o >= o1) & (o <= c1) & (o1 >= o2) & (o1 <= c2))
    p["Three Black Crows"] = (bear & (d1 < 0) & (d2 < 0) & strong & s1 & s2 & (c < c1) & (c1 < c2)
                              & (o <= o1) & (o >= c1) & (o1 <= o2) & (o1 >= c2))

    # Five-candle continuation: long candle, three small counter candles inside its range, breakout.
    long4 = long_.shift(4, fill_value=False)
    inner_in = pd.Series(True, index=df.index)
    for k in (1, 2, 3):
        inner_in &= (np.maximum(o, c).shift(k) <= h.shift(4)) & (np.minimum(o, c).shift(k) >= l.shift(4)) & (body.shift(k) < 0.6 * body.shift(4))
    p["Rising Three Methods"] = long4 & (d.shift(4) > 0) & inner_in & (c.shift(1) < c.shift(3)) & bull & (c > c.shift(4))
    p["Falling Three Methods"] = long4 & (d.shift(4) < 0) & inner_in & (c.shift(1) > c.shift(3)) & bear & (c < c.shift(4))
    return pd.DataFrame({k: p[k].fillna(False).astype(bool) for k in BIAS}, index=df.index)


def describe(df: pd.DataFrame, i: int = -1) -> dict:
    a = anatomy(df)
    row = a.iloc[i]
    d = a["dir"].to_numpy()
    i = i % len(df)
    run = 1
    while i - run >= 0 and d[i - run] == d[i] != 0:
        run += 1
    mean_rng = a["range"].iloc[max(0, i - 20):i].mean()
    strength = 0.0 if not mean_rng or np.isnan(mean_rng) else float(row.body / mean_rng)
    rejection = ("lower (buyers)" if row.lower_ratio >= 0.5 else
                 "upper (sellers)" if row.upper_ratio >= 0.5 else "none")
    return {"body": float(row.body), "upper_wick": float(row.upper), "lower_wick": float(row.lower),
            "body_ratio": float(row.body_ratio), "strength": round(strength, 2), "rejection": rejection,
            "consecutive": int(run if d[i] else 0), "direction": int(d[i])}


def recent(df: pd.DataFrame, lookback: int = 100, disabled=()) -> list[dict]:
    m = detect(df).tail(lookback)
    out = []
    for idx, row in m.iterrows():
        for name in row.index[row.values]:
            if name not in disabled:
                t = int(df.time.loc[idx])
                bias = BIAS[name]
                pos = df.index.get_loc(idx)
                confirmed = None  # confirmation = the following completed candle agrees with the bias
                if bias and pos + 1 < len(df):
                    nxt = df.close.iloc[pos + 1] - df.open.iloc[pos + 1]
                    confirmed = bool(np.sign(nxt) == bias)
                out.append({"time": t, "name": name, "bias": bias, "confirmed": confirmed})
    return out
