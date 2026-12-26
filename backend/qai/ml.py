"""Features, training, calibration and walk-forward evaluation. Chronological splits only."""
import hashlib
import hmac
import io

import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.frozen import FrozenEstimator
from sklearn.inspection import permutation_importance
from sklearn.model_selection import TimeSeriesSplit

from . import indicators as I
from . import patterns as P

MIN_ROWS = 600
DEFAULT_CFG = {"algorithms": ["random_forest", "gradient_boosting"], "n_estimators": 150,
               "max_depth": 4, "min_samples_leaf": 25, "seed": 42}


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    """Row i describes candles <= i. All features are scale-free."""
    a = P.anatomy(df)
    atr = I.atr(df).replace(0, np.nan)
    f = pd.DataFrame(index=df.index)
    for k in range(5):
        f[f"ret_{k}"] = df.close.diff().shift(k) / atr
        f[f"dir_{k}"] = a["dir"].shift(k)
    for k in range(3):
        for col in ("body_ratio", "upper_ratio", "lower_ratio"):
            f[f"{col}_{k}"] = a[col].shift(k)
    for n in (3, 5, 10, 20):
        f[f"mom_{n}"] = (df.close - df.close.shift(n)) / atr
        f[f"bulls_{n}"] = (a["dir"] > 0).astype(float).rolling(n).mean()
        hi, lo = df.high.rolling(n).max(), df.low.rolling(n).min()
        f[f"pos_{n}"] = (df.close - lo) / (hi - lo).replace(0, np.nan)
    f["rsi"] = I.rsi(df.close) / 100
    f["macd_hist"] = I.macd(df.close)[2] / atr
    for n in (9, 21, 50):
        f[f"ema{n}_dist"] = (df.close - I.ema(df.close, n)) / atr
    f["stoch_k"] = I.stochastic(df)[0] / 100
    adx, pdi, mdi = I.adx(df)
    f["adx"], f["di_diff"] = adx / 100, (pdi - mdi) / 100
    up, _, low = I.bollinger(df.close)
    f["bb_pos"] = (df.close - low) / (up - low).replace(0, np.nan)
    f["vol_ratio"] = atr / atr.rolling(50).mean()
    pats = P.detect(df)
    for name in P.BIAS:
        f["pat_" + name] = pats[name].astype(float)
    # Flat stretches give undefined ratios: treat as 0 after the warm-up period.
    f = f.replace([np.inf, -np.inf], np.nan)
    f.iloc[60:] = f.iloc[60:].fillna(0.0)
    return f


def dataset(df: pd.DataFrame, tf: int):
    """X at candle i, y = direction of candle i+1. Neutral targets and gapped targets are excluded."""
    X = build_features(df)
    nxt = np.sign(df.close.shift(-1) - df.open.shift(-1))
    contiguous = df.time.shift(-1) - df.time == tf
    mask = X.notna().all(axis=1) & contiguous & nxt.isin([1, -1])
    return X[mask], (nxt[mask] > 0).astype(int), df.time[mask] + tf


def _estimator(name: str, cfg: dict):
    if name == "random_forest":
        return RandomForestClassifier(n_estimators=cfg["n_estimators"], max_depth=cfg["max_depth"],
                                      min_samples_leaf=cfg["min_samples_leaf"], random_state=cfg["seed"], n_jobs=1)
    if name == "gradient_boosting":
        return GradientBoostingClassifier(n_estimators=min(cfg["n_estimators"], 100), max_depth=min(cfg["max_depth"], 3),
                                          learning_rate=0.03, subsample=0.8,
                                          min_samples_leaf=cfg["min_samples_leaf"], random_state=cfg["seed"])
    raise ValueError(f"Unknown algorithm: {name}")


def _fit_calibrated(name, cfg, X, y):
    """Fit on the older 80%, sigmoid-calibrate on the newer 20% (one-row gap between them)."""
    cut = int(len(X) * 0.8)
    base = _estimator(name, cfg).fit(X.iloc[:cut], y.iloc[:cut])
    model = CalibratedClassifierCV(FrozenEstimator(base), method="sigmoid")
    model.fit(X.iloc[cut + 1:], y.iloc[cut + 1:])
    return model, base


def wilson_lower(hits: int, n: int, z: float = 2.576) -> float:
    if not n:
        return 0.0
    p = hits / n
    return float((p + z * z / (2 * n) - z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n))


def metrics(y: np.ndarray, p: np.ndarray, base_rate: float, band: float = 0.0) -> dict:
    """band > 0 means only predictions with |p-0.5| > band are counted as signals (coverage)."""
    y, p = np.asarray(y), np.asarray(p)
    take = np.abs(p - 0.5) > band
    pred, act = (p[take] > 0.5).astype(int), y[take]
    n = int(take.sum())
    tp, tn = int(((pred == 1) & (act == 1)).sum()), int(((pred == 0) & (act == 0)).sum())
    fp, fn = int(((pred == 1) & (act == 0)).sum()), int(((pred == 0) & (act == 1)).sum())
    div = lambda a, b: round(a / b, 4) if b else None
    f1 = lambda pr, rc: round(2 * pr * rc / (pr + rc), 4) if pr and rc else None
    pb, rb, ps, rs = div(tp, tp + fp), div(tp, tp + fn), div(tn, tn + fn), div(tn, tn + fp)
    bins = []
    for lo in np.arange(0, 1, 0.05):
        m = (p >= lo) & (p < lo + 0.05)
        if m.sum():
            bins.append({"predicted": float(p[m].mean()), "actual": float(y[m].mean()), "n": int(m.sum())})
    return {"samples": int(len(y)), "signals": n, "coverage": div(n, len(y)),
            "accuracy": div(tp + tn, n), "accuracy_ci_low": round(wilson_lower(tp + tn, n), 4),
            "bullish": {"accuracy": rb, "precision": pb, "recall": rb, "f1": f1(pb, rb)},
            "bearish": {"accuracy": rs, "precision": ps, "recall": rs, "f1": f1(ps, rs)},
            "brier": round(float(np.mean((p - y) ** 2)), 5) if len(y) else None,
            "brier_baseline": round(float(np.mean((base_rate - y) ** 2)), 5) if len(y) else None,
            "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn}, "calibration": bins}


def has_edge(m: dict) -> bool:
    """Evidence gate: 99% lower bound of accuracy above 50% AND probabilities beat the base rate."""
    return bool(m["samples"] >= 200 and m["brier"] is not None and m["brier"] < m["brier_baseline"]
                and m["accuracy_ci_low"] > 0.5)


def train(df: pd.DataFrame, tf: int, cfg: dict | None = None) -> dict:
    cfg = {**DEFAULT_CFG, **(cfg or {})}
    X, y, _ = dataset(df, tf)
    if len(X) < MIN_ROWS:
        raise ValueError(f"Need at least {MIN_ROWS} usable candles to train; have {len(X)}")
    split = int(len(X) * 0.8)
    Xd, yd, Xt, yt = X.iloc[:split], y.iloc[:split], X.iloc[split + 1:], y.iloc[split + 1:]
    if yd.nunique() < 2:
        raise ValueError("Training data contains only one direction")
    # Choose the algorithm by walk-forward Brier score inside the development data only.
    scores = {}
    for name in cfg["algorithms"]:
        fold = []
        for tr, va in TimeSeriesSplit(n_splits=3, gap=1).split(Xd):
            m, _ = _fit_calibrated(name, cfg, Xd.iloc[tr], yd.iloc[tr])
            fold.append(float(np.mean((m.predict_proba(Xd.iloc[va])[:, 1] - yd.iloc[va]) ** 2)))
        scores[name] = float(np.mean(fold))
    best = min(scores, key=scores.get)
    model, base = _fit_calibrated(best, cfg, Xd, yd)
    p = model.predict_proba(Xt)[:, 1]
    test = metrics(yt.to_numpy(), p, float(yd.mean()))
    # Edge gating must apply to actionable signals, not dilute them with near-50% WAIT cases.
    signal_test = metrics(yt.to_numpy(), p, float(yd.mean()), band=0.05)
    imp = permutation_importance(model, Xt, yt, n_repeats=3, random_state=cfg["seed"], scoring="neg_brier_score")
    top = sorted(zip(X.columns, imp.importances_mean), key=lambda kv: -kv[1])[:15]
    return {"model": model, "features": list(X.columns), "algorithm": best, "config": cfg,
            "walk_forward_brier": scores, "test": test, "signal_test": signal_test,
            "has_edge": has_edge(signal_test),
            "importance": [{"feature": k, "importance": float(v)} for k, v in top],
            "train_rows": int(split), "test_rows": int(len(Xt)),
            "trained_through": int(df.time.iloc[-1])}


def walk_forward(df: pd.DataFrame, tf: int, algorithm: str, cfg: dict | None = None, folds: int = 4) -> pd.DataFrame:
    """Every prediction comes from a model fitted only on earlier candles."""
    cfg = {**DEFAULT_CFG, **(cfg or {})}
    X, y, target = dataset(df, tf)
    if len(X) < MIN_ROWS:
        raise ValueError(f"Need at least {MIN_ROWS} usable candles to backtest; have {len(X)}")
    start = len(X) // 2
    edges = np.linspace(start, len(X), folds + 1).astype(int)
    out = []
    for a, b in zip(edges[:-1], edges[1:]):
        m, _ = _fit_calibrated(algorithm, cfg, X.iloc[:a - 1], y.iloc[:a - 1])
        out.append(pd.DataFrame({"row": X.index[a:b], "target_time": target.iloc[a:b].values,
                                 "p": m.predict_proba(X.iloc[a:b])[:, 1], "y": y.iloc[a:b].values,
                                 "base": float(y.iloc[:a - 1].mean())}))
    return pd.concat(out, ignore_index=True)


def dump(obj, secret: str) -> bytes:
    buf = io.BytesIO()
    joblib.dump(obj, buf, compress=3)
    raw = buf.getvalue()
    return hmac.new(secret.encode(), raw, hashlib.sha256).digest() + raw


def load(blob: bytes, secret: str):
    """Pickles execute code, so only artefacts signed with APP_SECRET are loaded."""
    sig, raw = blob[:32], blob[32:]
    if not hmac.compare_digest(sig, hmac.new(secret.encode(), raw, hashlib.sha256).digest()):
        raise ValueError("Model signature mismatch; retrain the model")
    return joblib.load(io.BytesIO(raw))
