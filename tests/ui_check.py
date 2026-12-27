"""Browser test: needs a built frontend and Python Playwright.  python tests/ui_check.py [screenshot_dir]"""
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from qai.server import create_app  # noqa: E402
from qai.service import App  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_engines import walk  # noqa: E402

PAGES = ["dashboard", "chart", "prediction", "analyzer", "patterns", "indicators", "timeframes", "signals",
         "history", "backtest", "performance", "model", "sources", "settings", "admin"]
PW = "Test-password-123"
shots = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp())

core = App(tempfile.mkdtemp())
core.auth.create_user("admin@example.com", PW, "admin")
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
srv = uvicorn.Server(uvicorn.Config(create_app(core), port=port, log_level="error"))
threading.Thread(target=srv.run, daemon=True).start()
while not srv.started:
    time.sleep(0.05)

def plant():
    """A series with a deliberately planted pattern, ending now, to exercise a directional result."""
    df = walk(2500, seed=3, momentum=0.2)
    df["time"] += (int(time.time()) // 60) * 60 - 60 - int(df.time.iloc[-1])
    asset = core.asset("EURUSD:forex")
    core.save_candles(asset, "1m", df.to_dict("records"), "csv")
    core.train(asset, "1m")


problems = []
with sync_playwright() as p:
    browser = p.chromium.launch()
    for label, size in (("desktop", (1366, 900)), ("phone", (390, 844)), ("tablet", (800, 1100))):
        page = browser.new_page(viewport={"width": size[0], "height": size[1]})
        page.on("pageerror", lambda e: problems.append(f"{label}: {e}"))
        page.on("console", lambda m: m.type == "error" and problems.append(f"{label} {page.url}: {m.text}"))
        page.on("dialog", lambda d: d.accept())
        page.on("response", lambda r: r.status >= 500 or r.status == 404 and problems.append(f"404 {r.url}"))
        page.goto(f"http://127.0.0.1:{port}/")
        page.fill("input[type=email]", "admin@example.com")
        page.fill("input[type=password]", PW)
        page.get_by_role("button", name="Sign in").click()
        page.get_by_test_id("category").wait_for(timeout=30000)
        for name in PAGES:
            page.goto(f"http://127.0.0.1:{port}/#/{name}")
            page.wait_for_load_state("networkidle")
            expect(page.get_by_text("Loading…")).to_have_count(0, timeout=30000)
            over = page.evaluate("document.documentElement.scrollWidth - innerWidth")
            if over > 1:
                problems.append(f"{label}: {name} scrolls sideways by {over}px")
            if page.get_by_role("alert").filter(has_text="Internal server error").count():
                problems.append(f"{label}: {name} server error")
            page.screenshot(path=str(shots / f"{label}-{name}.png"))
        if label == "desktop":  # exercise the buttons
            base = f"http://127.0.0.1:{port}/#/"
            page.goto(base + "model")
            page.get_by_role("button", name="Train model").click()
            expect(page.get_by_text("Model trained")).to_be_visible(timeout=120000)
            page.goto(base + "backtest")
            page.get_by_role("button", name="Run backtest").click()
            page.get_by_text("Calibration curve").wait_for(timeout=120000)
            page.screenshot(path=str(shots / "desktop-backtest-run.png"), full_page=True)
            page.goto(base + "chart")
            page.get_by_test_id("prediction-zone").wait_for()
            for b in ("Older", "Newer", "Zoom in", "Zoom out"):
                page.get_by_role("button", name=b).click()
            page.get_by_label("ADX").check()
            page.screenshot(path=str(shots / "desktop-chart-after.png"))
            page.goto(base + "admin")
            for tab in ["Website", "Assets", "Timeframes", "Indicators", "Patterns", "Thresholds", "Backtest", "Security", "Users", "Database", "Logs"]:
                page.get_by_role("button", name=tab, exact=True).click()
                page.wait_for_load_state("networkidle")
                if tab in ("Website", "Indicators", "Thresholds", "Backtest", "Security"):
                    page.get_by_role("button", name="Save").click()
                    expect(page.get_by_text("Saved", exact=True)).to_be_visible()
            page.goto(base + "indicators")
            page.get_by_role("button", name="Apply parameters").click()
            page.goto(base + "sources")
            page.get_by_label("CSV text").fill("time,open,high,low,close,volume\n2020-01-01T00:00:00Z,1,2,0.5,1.5,1")
            page.get_by_role("button", name="Import").click()
            expect(page.get_by_text("Demo data may only")).to_be_visible()
            problems[:] = [x for x in problems if "422" not in x]  # expected rejection above
            plant()
            page.get_by_label("Asset").select_option("EURUSD:forex")
            page.goto(base + "prediction")
            page.get_by_role("button", name="Analyse now").click()
            expect(page.get_by_test_id("category").first).to_contain_text("NEXT CANDLE", timeout=30000)
            page.get_by_test_id("prediction-zone").wait_for()
            page.screenshot(path=str(shots / "desktop-directional.png"))
        page.close()
    browser.close()
srv.should_exit = True
print("screenshots:", shots)
print("\n".join(problems) or "ALL UI CHECKS PASSED")
sys.exit(1 if problems else 0)
