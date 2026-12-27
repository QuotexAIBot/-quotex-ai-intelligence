"""Walk-forward backtest with per-pattern breakdown, replay rows and an optional payout simulation."""
from . import ml
from . import patterns as P


def run(df, tf: int, algorithm: str, model_cfg=None, signal: float = 0.55, payout: float | None = None,
        folds: int = 4) -> dict:
    res = ml.walk_forward(df, tf, algorithm, model_cfg, folds)
    band = signal - 0.5
    base = float(res.base.mean())
    out = {"algorithm": algorithm, "signal_threshold": signal,
           "all_predictions": ml.metrics(res.y, res.p, base),
           "signals_only": ml.metrics(res.y, res.p, base, band),
           "from": int(res.target_time.iloc[0]), "to": int(res.target_time.iloc[-1])}
    pats = P.detect(df)
    rows = res.row.to_numpy()
    by_pattern = []
    for name in P.BIAS:
        m = pats[name].to_numpy()[rows]
        if m.sum():
            hit = ((res.p[m] > 0.5).astype(int) == res.y[m]).mean()
            by_pattern.append({"pattern": name, "n": int(m.sum()), "accuracy": round(float(hit), 4)})
    out["by_pattern"] = by_pattern
    out["replay"] = [{"target_time": int(r.target_time), "p_up": round(float(r.p), 4), "actual_up": int(r.y)}
                     for r in res.tail(200).itertuples()]
    if payout is not None:
        sig = res[(res.p - 0.5).abs() > band]
        wins = int(((sig.p > 0.5).astype(int) == sig.y).sum())
        losses = len(sig) - wins
        out["simulation"] = {
            "payout": payout, "trades": len(sig), "wins": wins, "losses": losses,
            "net_units": round(wins * payout - losses, 2), "break_even_accuracy": round(1 / (1 + payout), 4),
            "note": "Hypothetical flat 1-unit stake. Ignores ties, slippage, delay and payout changes. "
                    "Directional accuracy is not profitability."}
    return out
