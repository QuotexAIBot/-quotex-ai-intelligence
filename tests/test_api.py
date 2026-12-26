"""End-to-end over real HTTP against the Starlette app, plus the Supabase adapters against a fake transport."""
import io
import json
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest
import uvicorn

from qai.server import create_app
from qai.service import App
from qai.store import SupabaseStore
from qai.auth import SupabaseAuth, ApiError

from test_engines import walk

PW = "Test-password-123"


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    df = walk(1500, seed=3, momentum=0.2)
    clock = Clock(int(df.time.iloc[1399]) + 61)  # just after candle 1399 closed
    core = App(str(tmp_path_factory.mktemp("d")), clock)
    core.auth.create_user("admin@x.io", PW, "admin")
    core.auth.create_user("view@x.io", PW, "viewer")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(create_app(core), port=port, log_level="error"))
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    while not srv.started:
        time.sleep(0.05)

    def call(method, path, body=None, token=None):
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"Authorization": f"Bearer {token}"} if token else {})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    yield call, core, clock, df
    srv.should_exit = True


def csv(df):
    return df[["time", "open", "high", "low", "close", "volume"]].to_csv(index=False)


def token(call, email):
    status, r = call("POST", "/api/auth/login", {"email": email, "password": PW})
    assert status == 200, r
    return r["token"]


def test_full_workflow(server):
    call, core, clock, df = server
    assert call("GET", "/api/health")[0] == 200
    assert call("GET", "/api/assets")[0] == 401
    assert call("POST", "/api/auth/login", {"email": "admin@x.io", "password": "wrong"})[0] == 401
    admin, viewer = token(call, "admin@x.io"), token(call, "view@x.io")
    assert call("GET", "/api/admin/settings", token=viewer)[0] == 403
    assert call("POST", "/api/model/train", {}, viewer)[0] == 403
    assert call("POST", "/api/auth/register", {"email": "n@x.io", "password": PW})[0] == 403

    sel = {"asset": "EURUSD:forex", "timeframe": "1m"}
    status, r = call("POST", "/api/candles/import", {**sel, "csv": csv(df.iloc[:1400])}, admin)
    assert status == 200 and r["imported"] == 1400, r
    assert call("POST", "/api/candles/import", {"asset": "DEMO-EURUSD:demo", "csv": csv(df.iloc[:5])}, admin)[0] == 422
    assert call("POST", "/api/candles/import", {**sel, "csv": csv(df.iloc[1400:1401])}, admin)[0] == 422  # not closed

    status, p = call("POST", "/api/predictions/next-candle", sel, admin)
    assert status == 200 and p["category"] == "WAIT" and p["probability_up"] is None and p["mode"] == "live"

    status, m = call("POST", "/api/model/train", sel, admin)
    assert status == 200 and m["has_edge"], m

    status, p = call("POST", "/api/predictions/next-candle", sel, admin)
    assert p["probability_up"] is not None and p["target_time"] == int(df.time.iloc[1400]), p
    status, again = call("POST", "/api/predictions/next-candle", sel, admin)
    assert again["prediction_id"] == p["prediction_id"]

    # the target candle closes; outcome is computed from real data
    clock.t = int(df.time.iloc[1400]) + 61
    call("POST", "/api/candles/import", {**sel, "csv": csv(df.iloc[1400:1401])}, admin)
    status, hist = call("GET", "/api/predictions/history?asset=EURUSD:forex", token=viewer)
    saved = next(h for h in hist if h["id"] == p["prediction_id"])
    actual = "BULLISH" if df.close.iloc[1400] > df.open.iloc[1400] else "BEARISH"
    assert saved["actual_direction"] == actual and saved["probability_up"] == p["probability_up"]
    if p["direction"] != "WAIT":
        assert saved["result"] == ("correct" if p["direction"] == actual else "incorrect")
    with pytest.raises(Exception):
        core.store.update("predictions", {"id": p["id"] if "id" in p else p["prediction_id"]}, {"direction": "X"})
    perf = call("GET", "/api/predictions/outcomes", token=viewer)[1]
    assert perf["overall"]["predictions"] >= 2
    assert "signals_only" in perf and "by_source" in perf and "by_direction" in perf

    for path in ("patterns/analyze", "indicators/analyze", "candles", "timeframes/analyze"):
        status, r = call("GET", f"/api/{path}?asset=EURUSD:forex&timeframe=1m", token=viewer)
        assert status == 200, (path, r)
    status, r = call("GET", "/api/indicators/analyze?rsi.period=7&ema.periods=5,10", token=viewer)
    assert status == 200 and "ema5" in r["series"], r
    assert call("GET", "/api/indicators/analyze?rsi.period=0", token=viewer)[0] == 422

    status, b = call("POST", "/api/backtesting", {**sel, "payout": 0.8}, admin)
    assert status == 200 and b["all_predictions"]["samples"] > 500, b

    assert call("PUT", "/api/admin/settings", {"thresholds": {"signal": 2}}, admin)[0] == 422
    assert call("PUT", "/api/admin/settings", {"website": {"name": "Mine"}}, admin)[1]["website"]["name"] == "Mine"
    assert call("GET", "/api/config")[1]["website"]["name"] == "Mine"
    assert call("POST", "/api/assets", {"symbol": "gbpusd", "market_type": "quotex_otc"}, admin)[0] == 200
    uid = next(u["id"] for u in call("GET", "/api/admin/users", token=admin)[1] if u["email"] == "view@x.io")
    assert call("POST", "/api/admin/users/role", {"id": uid, "role": "analyst"}, admin)[0] == 200
    assert call("POST", "/api/predictions/next-candle", {}, viewer)[0] == 200  # role applies immediately
    status, dump = call("GET", "/api/admin/export", token=admin)
    assert "local_credentials" not in dump and "password_hash" not in json.dumps(dump)
    assert call("POST", "/api/admin/import", {"admin_settings": dump["admin_settings"], "assets": dump["assets"]}, admin)[0] == 200
    assert call("GET", "/api/admin/logs", token=admin)[1]


def test_supabase_store_and_auth_requests():
    seen = []

    def opener(req, timeout):
        seen.append(req)
        if "/auth/v1/user" in req.full_url:
            return io.BytesIO(b'{"id":"u1"}')
        return io.BytesIO(b'[{"id":"u1","role":"admin"}]')

    s = SupabaseStore("https://p.supabase.co", "service", opener)
    s.select("assets", eq={"id": "A:demo"}, order="id", limit=5)
    s.insert("assets", [{"id": "x"}], "ignore", "id")
    assert "id=eq.A%3Ademo" in seen[0].full_url and "order=id.asc" in seen[0].full_url
    assert "resolution=ignore-duplicates" in seen[1].headers["Prefer"]
    assert SupabaseAuth(s, "https://p.supabase.co", "anon", opener).user("jwt")["role"] == "admin"
    with pytest.raises(ApiError):
        SupabaseAuth(s, "https://p", "anon", opener).create_user("a", "b", "c")
