import numpy as np
import pandas as pd
import pytest

from qai import data, indicators as I, ml, patterns as P, predict, backtest

T0 = 1_700_000_100 // 300 * 300


def frame(ohlc, tf=60):
    return data.frame([{"time": T0 + i * tf, "open": o, "high": h, "low": l, "close": c, "volume": 1}
                       for i, (o, h, l, c) in enumerate(ohlc)])


def walk(n, seed=1, momentum=0.0, tf=60):
    """momentum > 0 plants a real, learnable edge: candles tend to repeat the previous direction."""
    rng = np.random.default_rng(seed)
    price, prev, rows = 100.0, 1, []
    for _ in range(n):
        up = prev if rng.random() < 0.5 + momentum else -prev
        c = price + up * abs(rng.normal(0, 0.1)) + up * 0.01
        rows.append((price, max(price, c) + abs(rng.normal(0, 0.03)), min(price, c) - abs(rng.normal(0, 0.03)), c))
        price, prev = c, up
    return frame(rows, tf)


def test_sma_ema_known_values():
    s = pd.Series([1, 2, 3, 4, 5], dtype=float)
    assert I.sma(s, 3).tolist()[2:] == [2, 3, 4]
    assert I.ema(s, 3).tolist()[2:] == [2, 3, 4]  # seed 2, alpha .5


def test_rsi_extremes_and_wilder_value():
    assert I.rsi(pd.Series(np.arange(30.0))).iloc[-1] == 100
    assert I.rsi(pd.Series(np.arange(30.0)[::-1])).iloc[-1] == 0
    assert I.rsi(pd.Series(np.ones(30))).iloc[-1] == 50
    # changes +1,+1,-1 with period 2: avg gain 1 -> .5, avg loss 0 -> .5  => 50
    assert I.rsi(pd.Series([1.0, 2, 3, 2]), 2).iloc[-1] == 50


def test_other_indicators_match_definitions():
    df = walk(300)
    ind = I.compute_all(df)
    tr = max(df.high.iloc[1] - df.low.iloc[1], abs(df.high.iloc[1] - df.close.iloc[0]), abs(df.low.iloc[1] - df.close.iloc[0]))
    assert I.true_range(df).iloc[1] == pytest.approx(tr)
    window = df.close.iloc[-20:]
    assert ind["bb_upper"].iloc[-1] == pytest.approx(window.mean() + 2 * window.std(ddof=0))
    lo, hi = df.low.iloc[-14:].min(), df.high.iloc[-14:].max()
    raw = I.stochastic(df, 14, 3, 1)[0].iloc[-1]
    assert raw == pytest.approx(100 * (df.close.iloc[-1] - lo) / (hi - lo))
    assert 0 <= ind["adx"].iloc[-1] <= 100 and ind["atr"].iloc[-1] > 0
    assert ind["macd_hist"].iloc[-1] == pytest.approx(ind["macd"].iloc[-1] - ind["macd_signal"].iloc[-1])


def test_vwap_needs_volume():
    df = walk(50)
    df["volume"] = np.nan
    assert I.vwap(df).isna().all()


FLAT = [(10, 10.5, 9.5, 10.2), (10.2, 10.6, 9.8, 10.0)] * 5
DOWN = [(20 - i, 20.2 - i, 18.8 - i, 19 - i) for i in range(10)]  # ends at close 10
UP = [(i, i + 1.2, i - .2, i + 1) for i in range(10)]             # ends at close 10


@pytest.mark.parametrize("name,history,tail", [
    ("Hammer", DOWN, [(10, 10.22, 9.0, 10.2)]),
    ("Hanging Man", UP, [(10, 10.22, 9.0, 10.2)]),
    ("Inverted Hammer", DOWN, [(10, 11.2, 9.98, 10.2)]),
    ("Shooting Star", UP, [(10, 11.2, 9.98, 10.2)]),
    ("Doji", FLAT, [(10, 10.5, 9.5, 10.01)]),
    ("Dragonfly Doji", FLAT, [(10, 10.02, 9.0, 10.01)]),
    ("Gravestone Doji", FLAT, [(10, 11.0, 9.98, 10.01)]),
    ("Long-legged Doji", FLAT, [(10, 10.8, 9.2, 10.01)]),
    ("Bullish Marubozu", FLAT, [(10, 11.0, 10, 11.0)]),
    ("Bearish Marubozu", FLAT, [(11, 11, 10, 10)]),
    ("Spinning Top", FLAT, [(10, 10.6, 9.6, 10.2)]),
    ("Bullish Engulfing", DOWN, [(10, 10.1, 9.6, 9.7), (9.6, 10.5, 9.5, 10.3)]),
    ("Bearish Engulfing", UP, [(10, 10.4, 9.9, 10.3), (10.4, 10.5, 9.6, 9.8)]),
    ("Bullish Harami", DOWN, [(10, 10.1, 7.9, 8), (8.5, 9.1, 8.4, 9)]),
    ("Bearish Harami", UP, [(10, 12.1, 9.9, 12), (11.5, 11.6, 10.9, 11)]),
    ("Piercing Pattern", DOWN, [(10, 10.1, 7.9, 8), (7.9, 9.6, 7.8, 9.5)]),
    ("Dark Cloud Cover", UP, [(10, 12.1, 9.9, 12), (12.1, 12.2, 10.4, 10.5)]),
    ("Tweezer Top", UP, [(10, 11, 9.9, 10.8), (10.8, 11, 10.1, 10.2)]),
    ("Tweezer Bottom", DOWN, [(10, 10.1, 9, 9.2), (9.2, 9.9, 9, 9.8)]),
    ("Inside Bar", FLAT, [(10, 11, 9, 10.5), (10.2, 10.6, 9.8, 10.3)]),
    ("Outside Bar", FLAT, [(10, 10.6, 9.8, 10.3), (10.2, 11, 9, 10.5)]),
    ("Morning Star", DOWN, [(10, 10.1, 7.9, 8), (7.9, 8.1, 7.7, 7.95), (8, 9.7, 7.9, 9.6)]),
    ("Evening Star", UP, [(10, 12.1, 9.9, 12), (12.1, 12.3, 11.9, 12.05), (12, 12.1, 10.3, 10.4)]),
    ("Three White Soldiers", FLAT, [(10, 11.1, 9.9, 11), (10.5, 12.1, 10.4, 12), (11.5, 13.1, 11.4, 13)]),
    ("Three Black Crows", FLAT, [(13, 13.1, 11.9, 12), (12.5, 12.6, 10.9, 11), (11.5, 11.6, 9.9, 10)]),
    ("Rising Three Methods", FLAT, [(10, 13.1, 9.9, 13), (12.6, 12.7, 12, 12.1), (12.1, 12.2, 11.5, 11.6),
                                    (11.6, 11.7, 11, 11.1), (11.2, 13.6, 11.1, 13.5)]),
    ("Falling Three Methods", FLAT, [(13, 13.1, 9.9, 10), (10.4, 11, 10.3, 10.9), (10.9, 11.5, 10.8, 11.4),
                                     (11.4, 12, 11.3, 11.9), (11.8, 11.9, 9.4, 9.5)]),
])
def test_each_pattern_is_detected(name, history, tail):
    assert P.detect(frame(history + tail))[name].iloc[-1], name


def test_catalog_has_27_patterns_all_tested():
    assert len(P.BIAS) == 27


def test_no_look_ahead_in_features_and_patterns():
    df = walk(400, seed=5)
    full_f, full_p = ml.build_features(df), P.detect(df)
    for cut in (150, 260, 333):
        pd.testing.assert_frame_equal(ml.build_features(df.iloc[:cut]), full_f.iloc[:cut])
        pd.testing.assert_frame_equal(P.detect(df.iloc[:cut]), full_p.iloc[:cut])


def test_target_is_next_candle():
    df = walk(200)
    X, y, target = ml.dataset(df, 60)
    for i in X.index[:50]:
        assert y.loc[i] == int(df.close[i + 1] > df.open[i + 1])
        assert target.loc[i] == df.time[i + 1]


def test_metrics_by_hand():
    m = ml.metrics(np.array([1, 1, 0, 0]), np.array([.9, .4, .2, .8]), 0.5)
    assert m["confusion"] == {"tp": 1, "fp": 1, "fn": 1, "tn": 1}
    assert m["accuracy"] == 0.5 and m["brier"] == pytest.approx((.01 + .36 + .04 + .64) / 4)
    assert ml.metrics(np.array([1, 0]), np.array([.52, .9]), .5, band=.05)["coverage"] == 0.5


def test_planted_edge_is_learned_and_calibrated():
    df = walk(2500, seed=3, momentum=0.2)
    b = ml.train(df, 60, {"n_estimators": 60})
    assert b["has_edge"] and b["test"]["accuracy"] > 0.62
    assert b["test"]["brier"] < b["test"]["brier_baseline"]
    for bin_ in b["test"]["calibration"]:
        if bin_["n"] > 80:
            assert abs(bin_["predicted"] - bin_["actual"]) < 0.12
    r = predict.predict_next(df, 60, b)
    assert r["direction"] in ("BULLISH", "BEARISH") and r["target_time"] == df.time.iloc[-1] + 60
    assert r["probability_up"] + r["probability_down"] == pytest.approx(1)
    res = backtest.run(df, 60, "random_forest", {"n_estimators": 60}, payout=0.8)
    assert res["all_predictions"]["accuracy"] > 0.62
    assert res["simulation"]["break_even_accuracy"] == pytest.approx(0.5556)


def test_random_data_gives_wait():
    df = walk(2000, seed=11)
    b = ml.train(df, 60, {"n_estimators": 40})
    assert not b["has_edge"]
    assert predict.predict_next(df, 60, b)["category"] == "WAIT"


def test_wait_without_model_or_with_gaps():
    df = walk(200)
    r = predict.predict_next(df, 60, None)
    assert r["category"] == "WAIT" and r["probability_up"] is None
    gappy = df.drop(index=190)
    assert "Missing candles" in predict.predict_next(gappy, 60, None)["explanation"]
    assert predict.predict_next(df.head(20), 60, None)["category"] == "WAIT"


def test_validation_rejects_bad_and_open_candles():
    ok = {"time": T0, "open": 1, "high": 2, "low": .5, "close": 1.5}
    rows, bad = data.validate([ok, {**ok, "high": .1}, {**ok, "time": T0 + 7}, {**ok, "close": float("nan")},
                               {**ok, "time": T0 + 60}], 60, now=T0 + 90)
    assert len(rows) == 1 and len(bad) == 4


def test_resample_needs_complete_bucket():
    df = walk(14)  # T0 is a 5-minute boundary: two full buckets + 4 candles
    out = data.resample(df, 60, 300)
    assert len(out) == 2
    assert out.open.iloc[0] == df.open.iloc[0] and out.close.iloc[0] == df.close.iloc[4]
    assert out.high.iloc[0] == df.high.iloc[:5].max()


def test_signed_model_rejects_tampering():
    blob = bytearray(ml.dump({"a": 1}, "k" * 32))
    assert ml.load(bytes(blob), "k" * 32) == {"a": 1}
    blob[-1] ^= 1
    with pytest.raises(ValueError):
        ml.load(bytes(blob), "k" * 32)


def test_edge_gate_on_many_noise_series():
    passed = sum(ml.train(walk(2000, seed=s), 60, {"n_estimators": 40})["has_edge"] for s in range(11, 23))
    assert passed == 0


def test_signal_edge_gate_uses_actionable_predictions_only():
    # The full test set can look mediocre while the selected high-confidence subset is strong.
    from qai.ml import metrics, has_edge
    import numpy as np
    p = np.array([.51, .49] * 150 + [.9, .1] * 120)
    y = np.array([0, 1] * 150 + [1, 0] * 120)
    all_metrics = metrics(y, p, .5)
    signal_metrics = metrics(y, p, .5, band=.05)
    assert all_metrics["accuracy"] < .6
    assert signal_metrics["accuracy"] == 1.0
    assert has_edge(signal_metrics)


def test_signal_metrics_wait_cases_are_not_counted_as_signal_accuracy():
    from qai.ml import metrics
    import numpy as np
    result = metrics(np.array([1, 0, 1, 0]), np.array([.5, .5, .9, .1]), .5, band=.05)
    assert result["samples"] == 4
    assert result["signals"] == 2
    assert result["accuracy"] == 1.0
