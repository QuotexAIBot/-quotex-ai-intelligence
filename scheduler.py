"""Opt-in background prediction and authorised-feed scheduler.

Set QAI_SCHEDULER_ENABLED=1 to enable. The scheduler only uses closed candles,
never executes trades, and relies on the store's unique immutable prediction key
for idempotency across restarts or multiple workers.
"""
import logging
import os
import threading
import time

from . import TIMEFRAMES, data
from .auth import ApiError

log = logging.getLogger(__name__)


class PredictionScheduler:
    def __init__(self, app, interval: float = 5.0):
        self.app = app
        self.interval = max(2.0, float(interval))
        self._stop = threading.Event()
        self._thread = None

    @property
    def enabled(self):
        return os.environ.get("QAI_SCHEDULER_ENABLED", "0").lower() in ("1", "true", "yes")

    def start(self):
        if not self.enabled or (self._thread and self._thread.is_alive()):
            return False
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="qai-prediction-scheduler", daemon=True)
        self._thread.start()
        log.info("QAI background scheduler started")
        return True

    def stop(self):
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)

    def _sync_feed(self, asset, timeframe):
        if asset.get("market_type") == "demo" or not os.environ.get("LIVE_FEED_URL", "").startswith("https://"):
            return True
        try:
            raw = data.fetch_live(asset["symbol"], timeframe)
            rows, problems = data.validate(raw, TIMEFRAMES[timeframe], self.app.now())
            if rows:
                self.app.save_candles(asset, timeframe, rows, "live")
            if problems:
                log.warning("Live feed rejected %s rows for %s/%s", len(problems), asset["id"], timeframe)
            return True
        except Exception:
            log.exception("Authorised feed sync failed for %s/%s", asset["id"], timeframe)
            return False

    def run_once(self):
        """One deterministic pass; exposed for operations and tests."""
        assets = self.app.store.select("assets", eq={"enabled": 1})
        settings = self.app.settings()
        results = {"checked": 0, "saved_or_existing": 0, "skipped": 0, "feed_errors": 0}
        for asset in assets:
            for timeframe in settings["timeframes"]:
                results["checked"] += 1
                if not self._sync_feed(asset, timeframe):
                    results["feed_errors"] += 1
                try:
                    tf = TIMEFRAMES[timeframe]
                    df, _source = self.app.candles(asset, timeframe, 700)
                    if len(df) < settings["thresholds"]["min_candles"]:
                        results["skipped"] += 1
                        continue
                    # Only make a live forecast for the currently forming target candle.
                    target_start = int(df.time.iloc[-1]) + tf
                    now = self.app.now()
                    if not (target_start <= now < target_start + tf):
                        results["skipped"] += 1
                        continue
                    self.app.next_candle(asset, timeframe, save=True)
                    results["saved_or_existing"] += 1
                except ApiError:
                    results["skipped"] += 1
                except Exception:
                    log.exception("Prediction scheduler failed for %s/%s", asset["id"], timeframe)
                    results["skipped"] += 1
        return results

    def _run(self):
        while not self._stop.is_set():
            started = time.monotonic()
            try:
                self.run_once()
            except Exception:
                log.exception("Scheduler pass failed")
            self._stop.wait(max(0.1, self.interval - (time.monotonic() - started)))
