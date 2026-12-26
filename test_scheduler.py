import os

from qai.service import App
from qai.scheduler import PredictionScheduler


def test_scheduler_is_opt_in(monkeypatch, tmp_path):
    monkeypatch.delenv("QAI_SCHEDULER_ENABLED", raising=False)
    app = App(str(tmp_path))
    assert app.scheduler.enabled is False
    assert app.scheduler.start() is False


def test_scheduler_only_counts_assets_and_is_repeat_safe(monkeypatch, tmp_path):
    monkeypatch.setenv("QAI_SCHEDULER_ENABLED", "1")
    # Pin the clock inside a forming 1-minute candle.
    now = 1_800_000_030
    app = App(str(tmp_path), clock=lambda: now)
    scheduler = PredictionScheduler(app, 2)
    out = scheduler.run_once()
    assert out["checked"] > 0
    assert out["saved_or_existing"] >= 0
    # A second pass cannot create duplicate immutable predictions.
    before = len(app.store.select("predictions"))
    scheduler.run_once()
    after = len(app.store.select("predictions"))
    assert after == before
