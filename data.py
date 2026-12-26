"""Data adapters and validation: CSV import, demo generator, authorised read-only HTTP feed, resampling."""
import csv
import io
import json
import math
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import numpy as np
import pandas as pd

COLS = ["time", "open", "high", "low", "close", "volume"]
MAX_ROWS = 100_000


def parse_time(v: str) -> int:
    v = str(v).strip()
    try:
        n = float(v)
        return int(n / 1000 if n > 1e11 else n)
    except ValueError:
        dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
        return int((dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp())


def validate(rows: list[dict], tf: int, now: float) -> tuple[list[dict], list[str]]:
    """Keep only well-formed, aligned, CLOSED candles. Returns (rows sorted by time, problems)."""
    good, problems = {}, []
    for n, r in enumerate(rows, 1):
        try:
            t = parse_time(r.get("time", r.get("timestamp")))
            o, h, l, c = (float(r[k]) for k in ("open", "high", "low", "close"))
            v = r.get("volume")
            v = None if v in (None, "") else float(v)
            if not all(math.isfinite(x) and x > 0 for x in (o, h, l, c)):
                raise ValueError("prices must be positive finite numbers")
            if h < max(o, c, l) or l > min(o, c, h):
                raise ValueError("high/low inconsistent with open/close")
            if t % tf:
                raise ValueError("timestamp not aligned to the timeframe")
            if t + tf > now:
                raise ValueError("candle has not closed yet")
            good[t] = {"time": t, "open": o, "high": h, "low": l, "close": c, "volume": v}
        except (KeyError, ValueError, TypeError, OverflowError) as e:
            problems.append(f"row {n}: {e}")
    return [good[t] for t in sorted(good)], problems


def parse_csv(text: str, tf: int, now: float):
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    rows = []
    for i, r in enumerate(reader):
        if i >= MAX_ROWS:
            raise ValueError(f"CSV is limited to {MAX_ROWS} rows per import")
        rows.append({(k or "").strip().lower(): v for k, v in r.items()})
    return validate(rows, tf, now)


def demo_candles(seed: int, tf: int, n: int, now: float) -> list[dict]:
    """Synthetic random walk ending at the last closed bucket. By construction it has no predictable edge.
    Each candle depends only on (seed, its timestamp), so repeated calls agree."""
    end = int(now // tf) * tf - tf

    def price(t):  # deterministic smooth path + per-bucket noise
        rng = np.random.default_rng([seed, t // tf])
        base = 1.10 + 0.004 * math.sin(t / (tf * 97) + seed) + 0.002 * math.sin(t / (tf * 23))
        return base + rng.normal(0, 0.0004)

    out, prev = [], price(end - n * tf)
    for t in range(end - (n - 1) * tf, end + tf, tf):
        rng = np.random.default_rng([seed, t // tf, 7])
        c = price(t)
        wick = np.abs(rng.normal(0, 0.0002, 2))
        out.append({"time": t, "open": round(prev, 6), "high": round(max(prev, c) + wick[0], 6),
                    "low": round(min(prev, c) - wick[1], 6), "close": round(c, 6),
                    "volume": float(rng.integers(50, 500))})
        prev = c
    return out


def fetch_live(symbol: str, timeframe: str) -> list[dict]:
    """Authorised read-only feed that YOU are licensed to use. URL and token come from server env only.
    Expected response: JSON list of {time, open, high, low, close, volume?}. See docs/DATA_SOURCES.md."""
    base = os.environ.get("LIVE_FEED_URL", "")
    if not base.startswith("https://"):
        raise ValueError("No authorised live feed configured (set LIVE_FEED_URL to an https URL)")
    url = base + ("&" if "?" in base else "?") + urllib.parse.urlencode({"symbol": symbol, "timeframe": timeframe})
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {os.environ.get('LIVE_FEED_TOKEN', '')}"})
    with urllib.request.urlopen(req, timeout=10) as res:
        payload = json.loads(res.read(5_000_000))
    if not isinstance(payload, list):
        raise ValueError("Live feed must return a JSON list")
    return payload


def frame(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=COLS)
    df["volume"] = df.volume.astype(float)
    return df.astype({"time": "int64", "open": float, "high": float, "low": float, "close": float}).reset_index(drop=True)


def resample(df: pd.DataFrame, base_tf: int, tf: int) -> pd.DataFrame:
    """Build higher timeframe candles; a bucket is kept only if EVERY constituent candle exists."""
    g = df.groupby(df.time // tf * tf)
    out = g.agg(open=("open", "first"), high=("high", "max"), low=("low", "min"),
                close=("close", "last"), volume=("volume", "sum"), n=("close", "size"))
    out = out[out.n == tf // base_tf].drop(columns="n")
    out.index.name = "time"
    return out.reset_index()


def quality(df: pd.DataFrame, tf: int, now: float) -> dict:
    if df.empty:
        return {"status": "empty", "gaps_recent": 0, "age_seconds": None}
    gaps = int((df.time.tail(30).diff().dropna() != tf).sum())
    age = now - (int(df.time.iloc[-1]) + tf)
    status = "gappy" if gaps else "stale" if age > tf else "good"
    return {"status": status, "gaps_recent": gaps, "age_seconds": int(age)}
