# Data sources
Market types are kept apart (`quotex_otc`, `forex`, `demo`). Never import external Forex prices into an OTC asset: OTC prices are the broker's own, and the software cannot detect mislabelled files.

## CSV
    time,open,high,low,close,volume
    2026-01-05T10:00:00Z,1.10000,1.10040,1.09990,1.10020,
UTC, ISO-8601 or Unix seconds, aligned to the timeframe, closed candles only. First import of a timestamp wins.

## Demo
Synthetic random data. It has no real pattern, so WAIT is the correct answer.

## Authorised live feed
Only a source whose terms allow your use. Set LIVE_FEED_URL (https) and LIVE_FEED_TOKEN on the server. It is called as `URL?symbol=EURUSD&timeframe=1m` with a Bearer token and must return `[{"time","open","high","low","close","volume"}]`. Press "Sync live feed" to pull. No scraping, CAPTCHA bypass or private sessions.
