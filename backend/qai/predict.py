"""Next-ONE-candle prediction. Returns WAIT whenever the evidence is not there."""
import pandas as pd

from . import indicators as I
from . import ml
from . import patterns as P

DEFAULT_THRESHOLDS = {"signal": 0.55, "strong": 0.65, "require_edge": True, "min_candles": 60}


def predict_next(df: pd.DataFrame, tf: int, bundle: dict | None, thresholds: dict | None = None,
                 disabled_patterns=(), indicator_cfg: dict | None = None) -> dict:
    th = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    if df.empty:
        return {"category": "WAIT", "signal": "WAIT", "reasons": ["No candle data"], "probability_up": None}
    ind = I.compute_all(df, indicator_cfg)
    state = I.market_state(df, ind)
    conf = I.confirmations(df, ind)
    last = int(df.time.iloc[-1])
    found = [p for p in P.recent(df, 1, disabled_patterns)]
    reasons, p_up = [], None
    if len(df) < th["min_candles"]:
        reasons.append(f"Only {len(df)} candles; at least {th['min_candles']} are required")
    elif (df.time.tail(21).diff().dropna() != tf).any():
        reasons.append("Missing candles in the last 20; data is unreliable")
    elif bundle is None:
        reasons.append("No trained model for this asset and timeframe, so no probability is shown")
    else:
        x = ml.build_features(df).iloc[[-1]][bundle["features"]]
        if x.isna().any(axis=None):
            reasons.append("Not enough history to compute all model features")
        else:
            p_up = float(bundle["model"].predict_proba(x)[0, 1])

    category = "NEUTRAL"
    if p_up is not None:
        edge = max(p_up, 1 - p_up)
        if th["require_edge"] and not bundle["has_edge"]:
            reasons.append("This model has not shown a measurable edge on unseen data")
        elif edge <= th["signal"]:
            reasons.append(f"Probability is inside the uncertainty band (needs more than {th['signal']:.0%})")
        else:
            side = "BULLISH" if p_up > 0.5 else "BEARISH"
            category = f"STRONG {side}" if edge >= th["strong"] else side
    if reasons:
        category = "WAIT"

    score = sum(1 if c["bias"] == "bullish" else -1 if c["bias"] == "bearish" else 0 for c in conf)
    bulls = [c["name"] for c in conf if c["bias"] == "bullish"]
    bears = [c["name"] for c in conf if c["bias"] == "bearish"]
    text = (f"{'. '.join(reasons) + '. ' if reasons else ''}Trend: {state['trend']}; volatility: {state['volatility']}; structure: {state['structure']}. "
            f"Rules leaning up: {', '.join(bulls) or 'none'}. Leaning down: {', '.join(bears) or 'none'}. "
            + (f"Patterns on the last candle: {', '.join(p['name'] for p in found)}. " if found else "")
            + ("The probability comes from the calibrated model; the rule readings are context only."
               if p_up is not None else ""))
    by = {c["name"]: c for c in conf}
    return {
        "category": category,
        "direction": "WAIT" if category == "WAIT" else "BULLISH" if "BULLISH" in category else "BEARISH",
        "signal": "WAIT" if category == "WAIT" else "BUY BIAS" if "BULLISH" in category else "SELL BIAS",
        "probability_up": p_up,
        "probability_down": None if p_up is None else 1 - p_up,
        "confidence": None if p_up is None else max(p_up, 1 - p_up),
        "strength": None if p_up is None else round(abs(p_up - 0.5) * 200, 1),
        "input_candle_time": last,
        "target_time": last + tf,
        "reasons": reasons,
        "explanation": text,
        "trend": state["trend"], "volatility": state["volatility"], "structure": state["structure"],
        "rule_score": score,
        "indicators": conf,
        "patterns": [p["name"] for p in found],
        "rsi": None if pd.isna(ind["rsi"].iloc[-1]) else round(float(ind["rsi"].iloc[-1]), 2),
        "macd_status": by.get("MACD", {}).get("bias", "n/a"),
        "ema_status": by.get("EMA", {}).get("bias", "n/a"),
    }
