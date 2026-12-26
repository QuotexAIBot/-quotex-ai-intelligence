# Operations: automatic next-candle predictions

## Enable the scheduler

Set these variables on the backend host (not in frontend build settings):

- `QAI_SCHEDULER_ENABLED=1`
- `QAI_SCHEDULER_INTERVAL=5` (seconds; values below 2 are clamped)

Restart the backend. The scheduler is disabled by default. It checks enabled assets and configured timeframes, and writes at most one immutable prediction per asset/timeframe/target/model-version key. It only forecasts when the next target candle is currently forming. It does not place orders.

Use one backend instance for a single scheduler worker. The database uniqueness constraint prevents duplicate records, but multiple workers can still waste feed requests and CPU. Check `GET /api/admin/scheduler` as an admin and use `POST /api/admin/scheduler/run` for a manual one-pass diagnostic.

## Connect a licensed read-only feed

Set `LIVE_FEED_URL` to an HTTPS endpoint and `LIVE_FEED_TOKEN` to the provider token. The endpoint is called with `symbol` and `timeframe` query parameters and must return a JSON array:

```json
[
  {"time": 1800000000, "open": 1.1, "high": 1.101, "low": 1.099, "close": 1.1005, "volume": 123}
]
```

Only closed, timeframe-aligned candles with valid OHLC values are accepted. Feed credentials remain on the backend. This adapter is generic: it is not an official Quotex integration and must not be pointed at private endpoints or used with Quotex passwords/session cookies. Confirm your provider's licence and the market type (OTC vs Forex) before importing.

## Understand performance

The Performance page separates all predictions from actionable BULLISH/BEARISH signals; WAIT predictions are not included in signal accuracy. Metrics are descriptive and require a large, genuinely out-of-sample sample. They do not promise future performance or profitability. Check results by direction, asset, timeframe and data source before drawing conclusions.

Model training now applies the statistical edge gate to the actionable probability subset (`abs(p - 0.5) > 0.05`) rather than allowing near-50% WAIT cases to dominate the edge decision. The 99% Wilson lower bound and Brier-vs-base-rate checks still apply. This is deliberately conservative and may result in WAIT for every candle.
