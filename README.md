# QUOTEX AI INTELLIGENCE

Analysis-only next-candle research platform. It never trades, and never asks for Quotex passwords or cookies.

## Read this first
- Direction of one short candle is close to random. The app returns **WAIT** unless a model beats chance on unseen data (99% confidence bound and Brier score). Expect WAIT often, possibly always.
- Accuracy is not profit: at an 80% payout you need more than 55.6% correct just to break even.
- No Quotex live data is included. Use CSV import, or a feed you are authorised to use (docs/DATA_SOURCES.md).
- Check the law and foreign-exchange rules where you live before depositing money on any binary-options platform.

## Run on your computer (Python 3.13, Node 22)
    pip install -r requirements.txt
    cd frontend && npm install && npm run build && cd ..
    export PYTHONPATH=backend            # Windows PowerShell: $env:PYTHONPATH="backend"
    python -m qai.cli create-admin you@example.com
    uvicorn qai.main:app --app-dir backend
Open http://localhost:8000. API docs: /docs. No default password exists.

## First use
1. Data Source Settings: pick asset and timeframe, import CSV (600+ closed candles; several thousand is better).
2. AI Model Settings: Train model.
3. Backtesting: run the walk-forward test.
4. Next Candle Prediction: predictions are saved when requested, then scored when the target candle is imported.
5. Optional: set `QAI_SCHEDULER_ENABLED=1` on the backend host to run automatic prediction checks in the background. It only records a forecast while the target candle is forming. Use one backend instance for this worker; the unique prediction key prevents duplicates, but multiple workers can waste API/feed requests.
6. Optional: configure `LIVE_FEED_URL` and `LIVE_FEED_TOKEN` for a licensed HTTPS JSON candle feed. The feed must return closed candles with `time,open,high,low,close` fields. This is not a Quotex API connection unless your provider explicitly supplies authorised Quotex data.

## Layout
    backend/qai/  patterns.py (candle engine)  indicators.py  ml.py + predict.py (prediction)
                  backtest.py  data.py (adapters)  store.py  auth.py  service.py (API + admin)
    frontend/src/ 15 pages        database/ Supabase schema      tests/      docs/

## Tests
    pip install -r requirements-dev.txt
    pytest -q                   # engines, API, adapters
    bash tests/rls_test.sh      # database security (needs PostgreSQL installed)
    python tests/ui_check.py    # browser test (needs a built frontend and `playwright install chromium`)

## Verification status at delivery
Passed: engine and API tests (Starlette server, SQLite), Supabase schema/RLS on local PostgreSQL, browser run of all 15 pages at desktop, tablet and phone widths.

NOT yet run: the FastAPI entry point (`qai.main`; FastAPI was unavailable, `tests/test_fastapi.py` was skipped), `npm install`, TypeScript type check, Docker, GitHub Actions, and any real Supabase, Render or Netlify deployment. Supabase adapters were checked only against a fake transport.

## Differences from the specification
- The chart is a custom SVG component, not TradingView Lightweight Charts; the build uses esbuild, not Vite (neither package could be installed). Icons are Lucide via `react-icons`.
- Indicator parameter and pattern on/off settings affect analysis views, not the model's fixed features.
- Background scheduler is opt-in (`QAI_SCHEDULER_ENABLED=1`); it is disabled by default and needs a continuously running backend process. It cannot manufacture a live feed; configure an authorised provider separately.
- Model edge gating now evaluates the actionable probability subset (|p-0.5| > 0.05), not the full set diluted by near-50% cases. Signal-wise live accuracy is reported separately from overall prediction accuracy.
- XGBoost is not included (Random Forest and Gradient Boosting are).

## Upgrade notes (v1.1.0)
- Added an opt-in backend background scheduler (`QAI_SCHEDULER_ENABLED=1`) and admin status/manual-run endpoints. It records only forecasts for a currently forming candle and never places trades.
- Added automatic polling of a configured, licensed HTTPS candle feed. It is generic read-only ingestion, not a Quotex integration.
- Model edge gating now checks the actionable probability subset separately; Performance reports BUY/SELL-only accuracy, direction and source breakdowns.
- Added `docs/OPERATIONS.md` with scheduler/feed setup and operational caveats.
- Verification in this editing environment: Python compile check passed; 46 selected tests passed. Three long-running ML stress/training tests were deselected after the complete suite exceeded the execution time limit. `npm run build` could not run because the `esbuild` package is not installed here; install frontend dependencies and run the build/typecheck before deployment. No hosting or live feed was configured or deployed.
