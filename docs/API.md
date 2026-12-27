# API

Base URL = your backend. Send `Authorization: Bearer <token>` (from `POST /api/auth/login`). Errors are `{"error": "..."}`. FastAPI also serves `/docs`.

| Method | Path | Minimum role | Purpose |
|---|---|---|---|
| GET | `/api/health` | public | Health check |
| GET | `/api/config` | public | Public website configuration |
| POST | `/api/auth/login` | public | Sign in |
| POST | `/api/auth/register` | public | Self-registration (off by default) |
| GET | `/api/auth/me` | viewer | Current user |
| POST | `/api/auth/password` | viewer | Change own password |
| GET | `/api/assets` | viewer | List assets |
| POST | `/api/assets` | admin | Add asset |
| POST | `/api/assets/toggle` | admin | Enable or disable asset |
| GET | `/api/candles` | viewer | Closed candles |
| POST | `/api/candles/import` | analyst | Import CSV |
| POST | `/api/candles/sync` | analyst | Pull from the authorised feed |
| GET | `/api/patterns/analyze` | viewer | Detect patterns |
| GET | `/api/indicators/analyze` | viewer | Indicator values |
| GET | `/api/timeframes/analyze` | viewer | Multi-timeframe view |
| POST | `/api/predictions/next-candle` | analyst | Predict the next candle |
| GET | `/api/predictions/history` | viewer | Prediction history and signals |
| GET | `/api/predictions/outcomes` | viewer | Live performance |
| POST | `/api/backtesting` | analyst | Walk-forward backtest |
| GET | `/api/backtesting` | viewer | Saved backtests |
| GET | `/api/model/status` | viewer | Model versions |
| POST | `/api/model/train` | admin | Train a model |
| GET | `/api/admin/settings` | admin | Read settings |
| PUT | `/api/admin/settings` | admin | Change settings |
| GET | `/api/data-sources` | viewer | Data sources |
| POST | `/api/data-sources/toggle` | admin | Enable or disable a source |
| GET | `/api/admin/users` | admin | List users |
| POST | `/api/admin/users` | admin | Create user (local mode) |
| POST | `/api/admin/users/role` | admin | Change role |
| GET | `/api/admin/logs` | admin | Audit log |
| GET | `/api/admin/database` | admin | Row counts |
| GET | `/api/admin/export` | admin | Export data |
| POST | `/api/admin/import` | admin | Import data |

## Request fields

- `asset` is an id such as `EURUSD:quotex_otc`; `timeframe` is `1m`, `5m`, `15m`, `30m` or `1h` (query string for GET, JSON for POST).
- `POST /api/candles/import`: `{asset, timeframe, csv}`
- `POST /api/predictions/next-candle`: `{asset, timeframe, forming?: {time, open, high, low, close}}`
- `GET /api/predictions/history`: `asset, timeframe, direction, result, mode, from, to`
- `POST /api/backtesting`: `{asset, timeframe, algorithm?, payout?}`
- `POST /api/model/train`: `{asset, timeframe}`
- `PUT /api/admin/settings`: `{website?, timeframes?, thresholds?, indicators?, patterns_disabled?, model?, backtest?, security?}`
- `POST /api/admin/users`: `{email, password, role}`; `/users/role`: `{id, role}`
- `POST /api/assets`: `{symbol, market_type, name?}`; `/toggle`: `{id, enabled}`
