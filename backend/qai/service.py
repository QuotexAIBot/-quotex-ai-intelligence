"""Application logic and the route table (shared by the FastAPI and Starlette entry points)."""
import base64
import copy
import os
import re
import time
import uuid

from . import TIMEFRAMES, MARKET_TYPES, __version__, data, indicators, ml, patterns, predict, backtest
from .auth import ApiError, LocalAuth, SupabaseAuth, ROLES, app_secret
from .store import SqliteStore, SupabaseStore

DEFAULT_SETTINGS = {
    "website": {"name": "QUOTEX AI INTELLIGENCE", "accent": "#38bdf8", "notice": "Analysis only. Not financial advice."},
    "timeframes": list(TIMEFRAMES),
    "thresholds": predict.DEFAULT_THRESHOLDS,
    "indicators": indicators.DEFAULTS,
    "patterns_disabled": [],
    "model": ml.DEFAULT_CFG,
    "backtest": {"payout": 0.8, "folds": 4},
    "security": {"allow_registration": False, "session_hours": 12, "rate_limit_per_min": 240},
}
DEMO_HISTORY = 12_000  # one-minute candles


def _num(v, lo, hi, name, integer=False):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi or (integer and v != int(v)):
        raise ApiError(422, f"{name} must be {'a whole number' if integer else 'a number'} between {lo} and {hi}")
    return int(v) if integer else float(v)


def check_setting(key, v):
    if key not in DEFAULT_SETTINGS:
        raise ApiError(422, f"Unknown setting: {key}")
    if not isinstance(v, type(DEFAULT_SETTINGS[key])):
        raise ApiError(422, f"Wrong type for {key}")
    if key == "timeframes" and (not v or any(t not in TIMEFRAMES for t in v)):
        raise ApiError(422, "Choose at least one supported timeframe")
    if key == "patterns_disabled" and any(p not in patterns.BIAS for p in v):
        raise ApiError(422, "Unknown pattern name")
    if isinstance(v, dict):
        unknown = set(v) - set(DEFAULT_SETTINGS[key])
        if unknown:
            raise ApiError(422, f"Unknown fields in {key}: {', '.join(unknown)}")
    if key == "thresholds":
        _num(v.get("signal", .55), .5, .9, "signal")
        _num(v.get("strong", .65), v.get("signal", .55), .99, "strong")
        _num(v.get("min_candles", 60), 60, 5000, "min_candles", True)
        if not isinstance(v.get("require_edge", True), bool):
            raise ApiError(422, "require_edge must be true or false")
    if key == "indicators":
        for name, params in v.items():
            for p, x in params.items():
                if p not in indicators.DEFAULTS[name]:
                    raise ApiError(422, f"Unknown parameter {name}.{p}")
                if p == "periods":
                    if not isinstance(x, list) or not 1 <= len(x) <= 6:
                        raise ApiError(422, "EMA periods must be a list of 1-6 numbers")
                    for n in x:
                        _num(n, 2, 500, "EMA period", True)
                else:
                    _num(x, 0.5 if p == "std" else 1 if p in ("d", "smooth") else 2, 500, f"{name}.{p}", p != "std")
    if key == "model":
        algos = v.get("algorithms", ["random_forest"])
        if not algos or any(a not in ml.DEFAULT_CFG["algorithms"] for a in algos):
            raise ApiError(422, "Unknown algorithm")
        for p, lo, hi in (("n_estimators", 20, 500), ("max_depth", 2, 10), ("min_samples_leaf", 5, 500), ("seed", 0, 10**6)):
            if p in v:
                _num(v[p], lo, hi, p, True)
    if key == "backtest":
        _num(v.get("payout", .8), 0, 2, "payout")
        _num(v.get("folds", 4), 2, 8, "folds", True)
    if key == "security":
        _num(v.get("session_hours", 12), 1, 168, "session_hours", True)
        _num(v.get("rate_limit_per_min", 240), 30, 10000, "rate_limit_per_min", True)
    if key == "website":
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", v.get("accent", "#38bdf8")):
            raise ApiError(422, "accent must be a #rrggbb colour")
        if any(len(str(x)) > 200 for x in v.values()):
            raise ApiError(422, "Text is too long")


class App:
    def __init__(self, data_dir: str | None = None, clock=time.time):
        self.clock = clock
        self.data_dir = data_dir or os.environ.get("DATA_DIR", "var")
        os.makedirs(self.data_dir, exist_ok=True)
        url = os.environ.get("SUPABASE_URL")
        self.secret = app_secret(self.data_dir, bool(url))
        if url:
            self.store = SupabaseStore(url, os.environ["SUPABASE_SERVICE_ROLE_KEY"])
            self.auth = SupabaseAuth(self.store, url, os.environ["SUPABASE_ANON_KEY"])
        else:
            self.store = SqliteStore(os.path.join(self.data_dir, "qai.db"))
            self.auth = LocalAuth(self.store, self.secret)
        self._models = {}
        self.seed()
        from .scheduler import PredictionScheduler
        self.scheduler = PredictionScheduler(self, float(os.environ.get("QAI_SCHEDULER_INTERVAL", "5")))

    # ---------- basics ----------
    def now(self):
        return self.clock()

    def seed(self):
        self.store.insert("data_sources", [
            {"id": "demo", "name": "Demo generator", "kind": "demo", "description": "Synthetic random data. Not a market.", "enabled": 1},
            {"id": "csv", "name": "CSV import", "kind": "csv", "description": "Historical candles you supply.", "enabled": 1},
            {"id": "live", "name": "Authorised read-only feed", "kind": "live", "description": "Configured by server environment.", "enabled": 1},
        ], "ignore")
        self.store.insert("assets", [
            {"id": "DEMO-EURUSD:demo", "symbol": "DEMO-EURUSD", "market_type": "demo", "name": "Demo EUR/USD (synthetic)", "enabled": 1},
            {"id": "EURUSD:quotex_otc", "symbol": "EURUSD", "market_type": "quotex_otc", "name": "EUR/USD (OTC)", "enabled": 1},
            {"id": "EURUSD:forex", "symbol": "EURUSD", "market_type": "forex", "name": "EUR/USD", "enabled": 1},
        ], "ignore")

    def settings(self) -> dict:
        s = copy.deepcopy(DEFAULT_SETTINGS)
        for row in self.store.select("admin_settings"):
            if row["key"] in s:
                v = row["value"]
                s[row["key"]] = {**s[row["key"]], **v} if isinstance(v, dict) else v
        return s

    def log(self, user, action, detail=""):
        self.store.insert("audit_logs", [{"id": str(uuid.uuid4()), "created_at": int(self.now()),
                                          "user_id": user["id"] if user else None, "action": action, "detail": str(detail)[:500]}])

    def asset(self, asset_id):
        rows = self.store.select("assets", eq={"id": str(asset_id)})
        if not rows:
            raise ApiError(404, "Unknown asset")
        return rows[0]

    def tf(self, name) -> int:
        if name not in TIMEFRAMES or name not in self.settings()["timeframes"]:
            raise ApiError(422, "Unsupported or disabled timeframe")
        return TIMEFRAMES[name]

    # ---------- candles ----------
    def save_candles(self, asset, timeframe, rows, source) -> int:
        if (asset["market_type"] == "demo") != (source == "demo"):
            raise ApiError(422, "Demo data may only go into demo assets, and demo assets accept only demo data")
        src = self.store.select("data_sources", eq={"id": source})
        if src and not src[0]["enabled"]:
            raise ApiError(403, f"Data source '{source}' is disabled by the administrator")
        recs = [{"asset_id": asset["id"], "timeframe": timeframe, **r, "source": source,
                 "quality": "synthetic" if source == "demo" else "validated"} for r in rows]
        # First write wins: stored market history is never overwritten.
        n = self.store.insert("market_candles", recs, "ignore", "asset_id,timeframe,time")
        if n:
            self.resolve(asset["id"])
        return n

    def sync_demo(self, asset):
        if asset["market_type"] != "demo":
            return
        end = int(self.now() // 60) * 60 - 60
        last = self.store.select("market_candles", eq={"asset_id": asset["id"], "timeframe": "1m"},
                                 order="time", desc=True, limit=1, columns="time")
        missing = DEMO_HISTORY if not last else min(DEMO_HISTORY, (end - last[0]["time"]) // 60)
        if missing > 0:
            seed = sum(map(ord, asset["id"]))
            self.save_candles(asset, "1m", data.demo_candles(seed, 60, int(missing), self.now()), "demo")

    def candles(self, asset, timeframe, limit=500):
        """Stored candles for a timeframe, or complete buckets built from a lower stored timeframe."""
        tf = TIMEFRAMES[timeframe]
        self.sync_demo(asset)

        def stored(name, n):
            rows = self.store.select("market_candles", eq={"asset_id": asset["id"], "timeframe": name},
                                     order="time", desc=True, limit=n)
            return rows[::-1]

        rows = stored(timeframe, limit)
        sources = sorted({r["source"] for r in rows})
        df = data.frame(rows)
        for name, base in sorted(TIMEFRAMES.items(), key=lambda kv: -kv[1]):
            if base < tf and tf % base == 0:
                low = stored(name, min(limit * (tf // base), 20_000))
                if low:
                    built = data.resample(data.frame(low), base, tf)
                    if len(built) and (df.empty or built.time.iloc[-1] > df.time.iloc[-1]):
                        import pandas as pd
                        df = pd.concat([df, built[~built.time.isin(df.time)]]).sort_values("time").reset_index(drop=True)
                        sources = sorted(set(sources) | {r["source"] for r in low})
                    break
        return df.tail(limit).reset_index(drop=True), "+".join(sources) or "none"

    # ---------- models ----------
    def active_model(self, asset_id, timeframe):
        rows = self.store.select("model_versions", eq={"asset_id": asset_id, "timeframe": timeframe, "active": 1},
                                 columns="id", limit=1)
        if not rows:
            return None, None
        mid = rows[0]["id"]
        if mid not in self._models:
            art = self.store.select("model_versions", eq={"id": mid}, columns="artifact")[0]["artifact"]
            self._models[mid] = ml.load(base64.b64decode(art), self.secret)
        return mid, self._models[mid]

    def train(self, asset, timeframe):
        df, source = self.candles(asset, timeframe, 20_000)
        try:
            bundle = ml.train(df, TIMEFRAMES[timeframe], self.settings()["model"])
        except ValueError as e:
            raise ApiError(422, str(e))
        mid = f"{time.strftime('%Y%m%d-%H%M%S', time.gmtime(self.now()))}-{uuid.uuid4().hex[:6]}"
        keep = {k: bundle[k] for k in ("test", "signal_test", "walk_forward_brier", "importance", "train_rows", "test_rows", "config")}
        self.store.update("model_versions", {"asset_id": asset["id"], "timeframe": timeframe}, {"active": 0})
        self.store.insert("model_versions", [{
            "id": mid, "asset_id": asset["id"], "timeframe": timeframe, "algorithm": bundle["algorithm"],
            "metrics": {**keep, "data_source": source}, "has_edge": int(bundle["has_edge"]),
            "artifact": base64.b64encode(ml.dump(bundle, self.secret)).decode(),
            "trained_through": bundle["trained_through"], "created_at": int(self.now()), "active": 1}])
        self._models[mid] = bundle
        return {"id": mid, "algorithm": bundle["algorithm"], "has_edge": bundle["has_edge"], **keep}

    # ---------- predictions ----------
    def next_candle(self, asset, timeframe, forming=None, save=True):
        tf, s = self.tf(timeframe), self.settings()
        if not asset["enabled"]:
            raise ApiError(403, "This asset is disabled")
        df, source = self.candles(asset, timeframe, 600)
        mid, bundle = self.active_model(asset["id"], timeframe)
        provisional = bool(forming)
        if forming:
            import pandas as pd
            rows, bad = data.validate([forming], tf, float("inf"))
            if bad or (len(df) and rows[0]["time"] != df.time.iloc[-1] + tf) or rows[0]["time"] > self.now():
                raise ApiError(422, "The forming candle must be valid and directly follow the last closed candle")
            df = pd.concat([df, data.frame(rows)]).reset_index(drop=True)
        r = predict.predict_next(df, tf, bundle, s["thresholds"], s["patterns_disabled"], s["indicators"])
        now = self.now()
        q = data.quality(df if not provisional else df.iloc[:-1], tf, now)
        mode = "replay"
        if "target_time" in r:
            # Live while the target candle is still open. The inputs are closed candles only, so
            # nothing from the target candle can reach the model.
            mode = "live" if now < r["target_time"] + tf else "replay"
        if mode == "replay" and not df.empty:
            msg = "Data is stale: the candle after the last one stored has already closed"
            r.update(category="WAIT", direction="WAIT", signal="WAIT", reasons=[msg, *r.get("reasons", [])])
            r["explanation"] = msg + ". " + r.get("explanation", "")
        if asset["market_type"] == "quotex_otc" and "live" not in source:
            r["warning"] = "No authorised live Quotex data. This uses only the OTC candles you imported."
        elif asset["market_type"] == "demo":
            r["warning"] = "Synthetic demo data. It says nothing about any real market."
        r.update(asset_id=asset["id"], asset=asset["name"], market_type=asset["market_type"], timeframe=timeframe,
                 data_source=source, data_quality=q, model_version=mid, mode=mode, provisional=provisional,
                 analysis_time=int(now))
        if save and not provisional and "target_time" in r:
            r.update(self._record(r))
        return r

    def _record(self, r):
        version = r["model_version"] or "none"
        key = {"asset_id": r["asset_id"], "timeframe": r["timeframe"], "target_time": r["target_time"], "model_version": version}
        rec = {**key, "id": str(uuid.uuid4()), "input_candle_time": r["input_candle_time"], "created_at": r["analysis_time"],
               "category": r["category"], "direction": r["direction"], "probability_up": r["probability_up"],
               "confidence": r["confidence"], "strength": r["strength"], "data_source": r["data_source"], "mode": r["mode"],
               "details": {k: r[k] for k in ("patterns", "rsi", "macd_status", "ema_status", "trend", "volatility",
                                             "explanation", "market_type", "asset")}}
        self.store.insert("predictions", [rec], "ignore", "asset_id,timeframe,target_time,model_version")
        saved = self.store.select("predictions", eq=key, limit=1)[0]
        self.resolve(r["asset_id"])
        out = {"prediction_id": saved["id"], "first_saved_at": saved["created_at"]}
        # The ORIGINAL saved prediction is authoritative for this target candle.
        for k in ("category", "direction", "probability_up", "confidence", "strength", "mode"):
            out[k] = saved[k]
        p = saved["probability_up"]
        out["probability_down"] = None if p is None else 1 - p
        out["signal"] = "WAIT" if saved["direction"] == "WAIT" else "BUY BIAS" if saved["direction"] == "BULLISH" else "SELL BIAS"
        return out

    def resolve(self, asset_id):
        done = {o["prediction_id"] for o in self.store.select("prediction_outcomes", columns="prediction_id")}
        for p in self.store.select("predictions", eq={"asset_id": asset_id}, order="target_time", desc=True, limit=500):
            if p["id"] in done:
                continue
            df_row = self.store.select("market_candles", eq={"asset_id": asset_id, "timeframe": p["timeframe"], "time": p["target_time"]})
            if not df_row:  # higher timeframe built from lower candles
                tf = TIMEFRAMES[p["timeframe"]]
                for name, base in TIMEFRAMES.items():
                    if base >= tf or tf % base:
                        continue
                    low = self.store.select("market_candles", eq={"asset_id": asset_id, "timeframe": name},
                                            gte={"time": p["target_time"]}, lte={"time": p["target_time"] + tf - base}, order="time")
                    if len(low) == tf // base:
                        df_row = [{"open": low[0]["open"], "close": low[-1]["close"]}]
                        break
            if not df_row:
                continue
            o, c = df_row[0]["open"], df_row[0]["close"]
            actual = "BULLISH" if c > o else "BEARISH" if c < o else "NEUTRAL"
            correct = None if p["direction"] == "WAIT" or actual == "NEUTRAL" else int(actual == p["direction"])
            self.store.insert("prediction_outcomes", [{"prediction_id": p["id"], "actual_direction": actual,
                              "correct": correct, "resolved_at": int(self.now())}], "ignore", "prediction_id")

    def history(self, q):
        eq = {k: q[k] for k in ("timeframe", "direction", "mode") if q.get(k)}
        if q.get("asset"):
            eq["asset_id"] = q["asset"]
        gte, lte = {}, {}
        try:
            if q.get("from"):
                gte["target_time"] = data.parse_time(q["from"])
            if q.get("to"):
                lte["target_time"] = data.parse_time(q["to"]) + 86399
        except ValueError:
            raise ApiError(422, "Dates must look like 2026-12-31")
        rows = self.store.select("predictions", eq=eq, gte=gte, lte=lte, order="created_at", desc=True, limit=1000)
        outs = {o["prediction_id"]: o for o in self.store.select("prediction_outcomes")}
        for r in rows:
            o = outs.get(r["id"])
            r["actual_direction"] = o and o["actual_direction"]
            r["result"] = ("pending" if not o else "correct" if o["correct"] == 1 else "incorrect" if o["correct"] == 0
                           else "tie" if r["direction"] != "WAIT" else "no_signal")
        if q.get("result"):
            rows = [r for r in rows if r["result"] == q["result"]]
        return rows

    def performance(self):
        rows = self.history({"mode": "live"})

        def summary(items):
            n = sum(r["result"] in ("correct", "incorrect") for r in items)
            hit = sum(r["result"] == "correct" for r in items)
            return {"predictions": len(items), "scored": n, "correct": hit, "accuracy": hit / n if n else None,
                    "ties": sum(r["result"] == "tie" for r in items), "waits": sum(r["direction"] == "WAIT" for r in items)}

        def group(key):
            g = {}
            for r in rows:
                for k in key(r):
                    g.setdefault(k, []).append(r)
            return [{"name": k, **summary(v)} for k, v in sorted(g.items())]

        scored = [r for r in rows if r["result"] in ("correct", "incorrect")]
        signals = [r for r in scored if r["direction"] in ("BULLISH", "BEARISH")]
        signal_hits = sum(r["result"] == "correct" for r in signals)
        signal_summary = {"signals": len(signals), "correct": signal_hits,
                          "incorrect": len(signals) - signal_hits,
                          "accuracy": signal_hits / len(signals) if signals else None,
                          "bullish": summary([r for r in signals if r["direction"] == "BULLISH"]),
                          "bearish": summary([r for r in signals if r["direction"] == "BEARISH"])}
        timeline, n, hit = [], 0, 0
        for r in sorted(rows, key=lambda r: r["target_time"]):
            if r["result"] in ("correct", "incorrect") and r["direction"] != "WAIT":
                n, hit = n + 1, hit + (r["result"] == "correct")
                timeline.append({"time": r["target_time"], "accuracy": hit / n})
        return {"overall": summary(rows), "signals_only": signal_summary,
                "by_asset": group(lambda r: [r["asset_id"]]),
                "by_timeframe": group(lambda r: [r["timeframe"]]),
                "by_source": group(lambda r: [r["data_source"]]),
                "by_direction": group(lambda r: [r["direction"]]),
                "by_pattern": group(lambda r: (r["details"] or {}).get("patterns", [])), "timeline": timeline}


# ---------- HTTP handlers: fn(app, ctx) ----------
def _asset_tf(app, src):
    asset = app.asset(src.get("asset") or "DEMO-EURUSD:demo")
    timeframe = src.get("timeframe") or "1m"
    app.tf(timeframe)
    return asset, timeframe


def health(app, c):
    return {"status": "ok", "version": __version__, "auth": app.auth.mode, "time": int(app.now())}


def public_config(app, c):
    s = app.settings()
    return {"website": s["website"], "timeframes": s["timeframes"], "auth": app.auth.mode,
            "allow_registration": s["security"]["allow_registration"] and app.auth.mode == "local"}


def login(app, c):
    token = app.auth.login(c.body.get("email", ""), c.body.get("password", ""), app.settings()["security"]["session_hours"])
    user = app.auth.user(token)
    app.log(user, "login")
    return {"token": token, "user": user}


def register(app, c):
    if not app.settings()["security"]["allow_registration"]:
        raise ApiError(403, "Registration is disabled")
    app.auth.create_user(c.body.get("email", ""), c.body.get("password", ""), "viewer")
    return {"ok": True}


def me(app, c):
    return c.user


def password(app, c):
    app.auth.change_password(c.user["id"], c.body.get("current", ""), c.body.get("new", ""))
    app.log(c.user, "password.change")
    return {"ok": True}


def assets(app, c):
    return app.store.select("assets", order="id")


def add_asset(app, c):
    symbol, market = str(c.body.get("symbol", "")).strip().upper(), c.body.get("market_type")
    if not re.fullmatch(r"[A-Z0-9_\-/]{3,20}", symbol) or market not in MARKET_TYPES:
        raise ApiError(422, "Symbol (3-20 characters) and market type are required")
    row = {"id": f"{symbol}:{market}", "symbol": symbol, "market_type": market,
           "name": str(c.body.get("name") or symbol)[:60], "enabled": 1}
    if not app.store.insert("assets", [row], "ignore"):
        raise ApiError(409, "Asset already exists")
    app.log(c.user, "asset.add", row["id"])
    return row


def toggle_asset(app, c):
    asset = app.asset(c.body.get("id"))
    app.store.update("assets", {"id": asset["id"]}, {"enabled": int(bool(c.body.get("enabled")))})
    app.log(c.user, "asset.toggle", asset["id"])
    return {"ok": True}


def candles(app, c):
    asset, timeframe = _asset_tf(app, c.query)
    try:
        limit = max(1, min(int(c.query.get("limit", 500)), 5000))
    except ValueError:
        raise ApiError(422, "limit must be a number")
    df, source = app.candles(asset, timeframe, limit)
    rows = df.astype(object).where(df.notna(), None).to_dict("records")
    return {"asset": asset, "timeframe": timeframe, "source": source,
            "quality": data.quality(df, TIMEFRAMES[timeframe], app.now()), "candles": rows}


def import_candles(app, c):
    asset, timeframe = _asset_tf(app, c.body)
    try:
        rows, problems = data.parse_csv(str(c.body.get("csv", "")), TIMEFRAMES[timeframe], app.now())
    except ValueError as e:
        raise ApiError(422, str(e))
    if not rows:
        raise ApiError(422, "No valid rows. " + "; ".join(problems[:5]))
    n = app.save_candles(asset, timeframe, rows, "csv")
    app.log(c.user, "candles.import", f"{asset['id']} {timeframe} {n}")
    return {"imported": n, "duplicates_skipped": len(rows) - n, "rejected": len(problems), "problems": problems[:20]}


def sync_live(app, c):
    asset, timeframe = _asset_tf(app, c.body)
    try:
        raw = data.fetch_live(asset["symbol"], timeframe)
    except (ValueError, OSError) as e:
        raise ApiError(503, f"Live feed unavailable: {e}. Use CSV import or the demo asset.")
    rows, problems = data.validate(raw, TIMEFRAMES[timeframe], app.now())
    return {"imported": app.save_candles(asset, timeframe, rows, "live"), "rejected": len(problems)}


def analyze_patterns(app, c):
    asset, timeframe = _asset_tf(app, c.query)
    df, source = app.candles(asset, timeframe, 500)
    found = patterns.recent(df, 200, app.settings()["patterns_disabled"]) if len(df) else []
    if found:
        app.store.insert("candle_patterns", [{"asset_id": asset["id"], "timeframe": timeframe, "time": p["time"],
                         "name": p["name"], "bias": p["bias"]} for p in found], "ignore", "asset_id,timeframe,time,name")
    return {"source": source, "catalog": patterns.BIAS, "patterns": found[::-1],
            "last_candle": patterns.describe(df) if len(df) else None}


def analyze_indicators(app, c):
    asset, timeframe = _asset_tf(app, c.query)
    df, source = app.candles(asset, timeframe, 600)
    cfg = app.settings()["indicators"]
    # Per-request parameter overrides, e.g. ?rsi.period=10
    override = copy.deepcopy(cfg)
    for k, v in c.query.items():
        name, _, p = k.partition(".")
        if p and name in override:
            try:
                override[name][p] = [int(x) for x in v.split(",")] if p == "periods" else float(v) if p == "std" else int(v)
            except ValueError:
                raise ApiError(422, f"Bad value for {k}")
    check_setting("indicators", override)
    if df.empty:
        return {"source": source, "params": override, "series": {}, "confirmations": [], "market": None, "time": []}
    ind = indicators.compute_all(df, override)
    series = {k: [None if x != x else round(float(x), 6) for x in v.tail(300)] for k, v in ind.items()}
    latest = {k: v[-1] for k, v in series.items()}
    app.store.insert("indicator_values", [{"asset_id": asset["id"], "timeframe": timeframe, "time": int(df.time.iloc[-1]),
                     "data": latest}], "ignore", "asset_id,timeframe,time")
    return {"source": source, "params": override, "time": df.time.tail(300).tolist(), "series": series,
            "latest": latest, "confirmations": indicators.confirmations(df, ind), "market": indicators.market_state(df, ind)}


def multi_timeframe(app, c):
    asset, base = _asset_tf(app, c.query)
    frames = []
    for name in app.settings()["timeframes"]:
        df, source = app.candles(asset, name, 300)
        fresh = data.quality(df, TIMEFRAMES[name], app.now())
        if len(df) < 60 or fresh["status"] != "good":
            frames.append({"timeframe": name, "available": False, "why": f"{len(df)} candles, {fresh['status']}"})
            continue
        r = app.next_candle(asset, name, save=False)
        momentum = df.close.iloc[-1] - df.close.iloc[-6]
        frames.append({"timeframe": name, "available": True, "trend": r["trend"], "category": r["category"],
                       "probability_up": r["probability_up"], "rule_score": r["rule_score"],
                       "momentum": "up" if momentum > 0 else "down" if momentum < 0 else "flat"})
    usable = [f for f in frames if f["available"]]
    up = [f["timeframe"] for f in usable if f["trend"] == "uptrend"]
    down = [f["timeframe"] for f in usable if f["trend"] == "downtrend"]
    agreement = ("insufficient data" if len(usable) < 2 else "conflicting" if up and down
                 else "aligned up" if up else "aligned down" if down else "no clear trend")
    return {"base": base, "frames": frames, "agreement": agreement, "up": up, "down": down,
            "higher": [f for f in usable if TIMEFRAMES[f["timeframe"]] > TIMEFRAMES[base]],
            "lower": [f for f in usable if TIMEFRAMES[f["timeframe"]] < TIMEFRAMES[base]]}


def next_candle(app, c):
    asset, timeframe = _asset_tf(app, c.body)
    forming = c.body.get("forming")
    if forming is not None and not isinstance(forming, dict):
        raise ApiError(422, "forming must be an object")
    return app.next_candle(asset, timeframe, forming)


def history(app, c):
    for a in app.store.select("assets", eq={"enabled": 1}):
        app.resolve(a["id"])
    return app.history(c.query)


def outcomes(app, c):
    history(app, c)
    return app.performance()


def run_backtest(app, c):
    asset, timeframe = _asset_tf(app, c.body)
    s = app.settings()
    df, source = app.candles(asset, timeframe, 12_000)
    algorithm = c.body.get("algorithm") or "random_forest"
    if algorithm not in ml.DEFAULT_CFG["algorithms"]:
        raise ApiError(422, "Unknown algorithm")
    payout = c.body.get("payout")
    if payout is not None:
        payout = _num(payout, 0, 2, "payout")
    try:
        res = backtest.run(df, TIMEFRAMES[timeframe], algorithm, s["model"], s["thresholds"]["signal"], payout, s["backtest"]["folds"])
    except ValueError as e:
        raise ApiError(422, str(e))
    res.update(asset_id=asset["id"], timeframe=timeframe, data_source=source)
    app.store.insert("backtest_results", [{"id": str(uuid.uuid4()), "asset_id": asset["id"], "timeframe": timeframe,
                     "created_at": int(app.now()), "params": {"algorithm": algorithm, "payout": payout}, "results": res}])
    app.log(c.user, "backtest.run", f"{asset['id']} {timeframe}")
    return res


def backtests(app, c):
    return app.store.select("backtest_results", order="created_at", desc=True, limit=20)


def model_status(app, c):
    return app.store.select("model_versions", order="created_at", desc=True, limit=50,
                            columns="id,asset_id,timeframe,algorithm,metrics,has_edge,trained_through,created_at,active")


def train(app, c):
    asset, timeframe = _asset_tf(app, c.body)
    res = app.train(asset, timeframe)
    app.log(c.user, "model.train", f"{asset['id']} {timeframe} {res['id']}")
    return res


def get_settings(app, c):
    return app.settings()


def put_settings(app, c):
    if not c.body:
        raise ApiError(422, "Nothing to save")
    s = app.settings()
    merged = {}
    for key, v in c.body.items():
        merged[key] = {**s[key], **v} if key in s and isinstance(v, dict) and isinstance(s[key], dict) else v
        check_setting(key, merged[key])
    for key, v in merged.items():
        app.store.insert("admin_settings", [{"key": key, "value": v}], "update", "key")
        app.log(c.user, "settings.update", key)
    return app.settings()


def data_sources(app, c):
    return {"sources": app.store.select("data_sources", order="id"),
            "live_configured": os.environ.get("LIVE_FEED_URL", "").startswith("https://"),
            "scheduler_enabled": app.scheduler.enabled}


def scheduler_status(app, c):
    thread = app.scheduler._thread
    return {"enabled": app.scheduler.enabled, "running": bool(thread and thread.is_alive()),
            "interval_seconds": app.scheduler.interval,
            "live_feed_configured": os.environ.get("LIVE_FEED_URL", "").startswith("https://"),
            "note": "Scheduler records forecasts only for the currently forming candle; it never places trades."}


def scheduler_run(app, c):
    result = app.scheduler.run_once()
    app.log(c.user, "scheduler.manual_run", result)
    return result


def toggle_source(app, c):
    app.store.update("data_sources", {"id": str(c.body.get("id"))}, {"enabled": int(bool(c.body.get("enabled")))})
    app.log(c.user, "source.toggle", c.body.get("id"))
    return {"ok": True}


def users(app, c):
    return app.store.select("profiles", order="email")


def add_user(app, c):
    app.auth.create_user(c.body.get("email", ""), c.body.get("password", ""), c.body.get("role", "viewer"))
    app.log(c.user, "user.add", c.body.get("email"))
    return {"ok": True}


def set_role(app, c):
    uid, role = str(c.body.get("id")), c.body.get("role")
    if role not in ROLES:
        raise ApiError(422, "Unknown role")
    if uid == c.user["id"] and role != "admin":
        raise ApiError(422, "You cannot remove your own admin role")
    app.store.update("profiles", {"id": uid}, {"role": role})
    app.log(c.user, "user.role", f"{uid} {role}")
    return {"ok": True}


def logs(app, c):
    return app.store.select("audit_logs", order="created_at", desc=True, limit=300)


EXPORT_TABLES = ["profiles", "data_sources", "assets", "market_candles", "candle_patterns", "indicator_values",
                 "predictions", "prediction_outcomes", "backtest_results", "admin_settings", "audit_logs"]


def database_info(app, c):
    return {"backend": type(app.store).__name__,
            "counts": {t: len(app.store.select(t, limit=100_000, columns="*")) for t in EXPORT_TABLES}}


def export(app, c):
    app.log(c.user, "database.export")
    return {t: app.store.select(t) for t in EXPORT_TABLES}


def import_data(app, c):
    """Restores assets, settings and candles. Predictions cannot be imported, so history cannot be forged."""
    d, done = c.body, {}
    for a in d.get("assets", []):
        if a.get("market_type") not in MARKET_TYPES or a.get("id") != f"{a.get('symbol')}:{a.get('market_type')}":
            raise ApiError(422, "Invalid asset in import")
        done["assets"] = done.get("assets", 0) + app.store.insert("assets", [{k: a[k] for k in ("id", "symbol", "market_type", "name", "enabled")}], "ignore")
    for row in d.get("admin_settings", []):
        check_setting(row.get("key"), row.get("value"))
        app.store.insert("admin_settings", [{"key": row["key"], "value": row["value"]}], "update", "key")
    groups = {}
    for r in d.get("market_candles", []):
        groups.setdefault((r.get("asset_id"), r.get("timeframe"), r.get("source")), []).append(r)
    for (aid, timeframe, source), rows in groups.items():
        if timeframe not in TIMEFRAMES or source not in ("demo", "csv", "live"):
            raise ApiError(422, "Invalid candle group in import")
        good, _ = data.validate(rows, TIMEFRAMES[timeframe], app.now())
        done["candles"] = done.get("candles", 0) + app.save_candles(app.asset(aid), timeframe, good, source)
    app.log(c.user, "database.import", done)
    return done


# (method, path, minimum role or None for public, handler, summary)
ROUTES = [
    ("GET", "/api/health", None, health, "Health check"),
    ("GET", "/api/config", None, public_config, "Public website configuration"),
    ("POST", "/api/auth/login", None, login, "Sign in"),
    ("POST", "/api/auth/register", None, register, "Self-registration (off by default)"),
    ("GET", "/api/auth/me", "viewer", me, "Current user"),
    ("POST", "/api/auth/password", "viewer", password, "Change own password"),
    ("GET", "/api/assets", "viewer", assets, "List assets"),
    ("POST", "/api/assets", "admin", add_asset, "Add asset"),
    ("POST", "/api/assets/toggle", "admin", toggle_asset, "Enable or disable asset"),
    ("GET", "/api/candles", "viewer", candles, "Closed candles"),
    ("POST", "/api/candles/import", "analyst", import_candles, "Import CSV"),
    ("POST", "/api/candles/sync", "analyst", sync_live, "Pull from the authorised feed"),
    ("GET", "/api/patterns/analyze", "viewer", analyze_patterns, "Detect patterns"),
    ("GET", "/api/indicators/analyze", "viewer", analyze_indicators, "Indicator values"),
    ("GET", "/api/timeframes/analyze", "viewer", multi_timeframe, "Multi-timeframe view"),
    ("POST", "/api/predictions/next-candle", "analyst", next_candle, "Predict the next candle"),
    ("GET", "/api/predictions/history", "viewer", history, "Prediction history and signals"),
    ("GET", "/api/predictions/outcomes", "viewer", outcomes, "Live performance"),
    ("POST", "/api/backtesting", "analyst", run_backtest, "Walk-forward backtest"),
    ("GET", "/api/backtesting", "viewer", backtests, "Saved backtests"),
    ("GET", "/api/model/status", "viewer", model_status, "Model versions"),
    ("POST", "/api/model/train", "admin", train, "Train a model"),
    ("GET", "/api/admin/settings", "admin", get_settings, "Read settings"),
    ("PUT", "/api/admin/settings", "admin", put_settings, "Change settings"),
    ("GET", "/api/data-sources", "viewer", data_sources, "Data sources"),
    ("GET", "/api/admin/scheduler", "admin", scheduler_status, "Background scheduler status"),
    ("POST", "/api/admin/scheduler/run", "admin", scheduler_run, "Run one scheduler pass"),
    ("POST", "/api/data-sources/toggle", "admin", toggle_source, "Enable or disable a source"),
    ("GET", "/api/admin/users", "admin", users, "List users"),
    ("POST", "/api/admin/users", "admin", add_user, "Create user (local mode)"),
    ("POST", "/api/admin/users/role", "admin", set_role, "Change role"),
    ("GET", "/api/admin/logs", "admin", logs, "Audit log"),
    ("GET", "/api/admin/database", "admin", database_info, "Row counts"),
    ("GET", "/api/admin/export", "admin", export, "Export data"),
    ("POST", "/api/admin/import", "admin", import_data, "Import data"),
]
