# Model and evaluation
- Features at candle *t* use candles up to *t* only (tested). Target: colour of candle *t+1*; dojis and gaps are excluded.
- Chronological 80/20 split. Algorithm chosen by 3-fold walk-forward Brier score inside the first 80%. Sigmoid calibration on the newest 20% of each training block. The last 20% is only for reporting.
- Edge gate: at least 200 test samples, Brier better than always guessing the base rate, and 99% Wilson lower bound of accuracy above 50%.
- Retraining repeatedly until the gate passes defeats it. Trust the live track record over any backtest, especially after several hundred scored signals.
- "Confidence" is the calibrated probability of the favoured side; "strength" is its distance from 50% on a 0-100 scale.
- WAIT is returned for: no model, no edge, probability inside the band, missing or stale candles, too little history.
