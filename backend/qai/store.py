"""Storage: SQLite (local development/tests) or Supabase PostgREST (production), same small interface."""
import json
import sqlite3
import threading
import urllib.parse
import urllib.request

JSON_COLS = {"data", "metrics", "details", "params", "results", "value"}

SQLITE_SCHEMA = """
create table if not exists profiles(id text primary key, email text unique not null, role text not null check(role in ('viewer','analyst','admin')), created_at integer);
create table if not exists local_credentials(user_id text primary key references profiles(id) on delete cascade, password_hash text not null);
create table if not exists data_sources(id text primary key, name text, kind text, description text, enabled integer default 1);
create table if not exists assets(id text primary key, symbol text not null, market_type text not null check(market_type in ('quotex_otc','forex','demo')), name text, enabled integer default 1, unique(symbol, market_type));
create table if not exists market_candles(asset_id text references assets(id), timeframe text, time integer, open real not null, high real not null, low real not null, close real not null, volume real, source text not null, quality text not null, primary key(asset_id, timeframe, time));
create table if not exists candle_patterns(asset_id text references assets(id), timeframe text, time integer, name text, bias integer, primary key(asset_id, timeframe, time, name));
create table if not exists indicator_values(asset_id text references assets(id), timeframe text, time integer, data text, primary key(asset_id, timeframe, time));
create table if not exists model_versions(id text primary key, asset_id text references assets(id), timeframe text, algorithm text, metrics text, has_edge integer, artifact text, trained_through integer, created_at integer, active integer);
create table if not exists predictions(id text primary key, asset_id text references assets(id), timeframe text, target_time integer, input_candle_time integer, created_at integer, category text, direction text, probability_up real, confidence real, strength real, model_version text not null, data_source text, mode text, details text, unique(asset_id, timeframe, target_time, model_version));
create table if not exists prediction_outcomes(prediction_id text primary key references predictions(id), actual_direction text, correct integer, resolved_at integer);
create table if not exists backtest_results(id text primary key, asset_id text references assets(id), timeframe text, created_at integer, params text, results text);
create table if not exists admin_settings(key text primary key, value text);
create table if not exists audit_logs(id text primary key, created_at integer, user_id text, action text, detail text);
create index if not exists ix_pred on predictions(asset_id, timeframe, target_time);
create index if not exists ix_pred_created on predictions(created_at);
create index if not exists ix_logs on audit_logs(created_at);
create trigger if not exists pred_no_update before update on predictions begin select raise(abort, 'predictions are immutable'); end;
create trigger if not exists pred_no_delete before delete on predictions begin select raise(abort, 'predictions are immutable'); end;
create trigger if not exists out_no_update before update on prediction_outcomes begin select raise(abort, 'outcomes are immutable'); end;
"""


def _enc(row: dict) -> dict:
    return {k: json.dumps(v) if k in JSON_COLS and v is not None else v for k, v in row.items()}


class SqliteStore:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.db.execute("pragma foreign_keys=on")
        self.db.executescript(SQLITE_SCHEMA)

    @staticmethod
    def _where(eq, gte, lte):
        parts, args = [], []
        for op, d in (("=", eq), (">=", gte), ("<=", lte)):
            for k, v in (d or {}).items():
                assert k.isidentifier()
                parts.append(f"{k}{op}?")
                args.append(v)
        return (" where " + " and ".join(parts)) if parts else "", args

    def select(self, table, eq=None, gte=None, lte=None, order=None, desc=False, limit=None, columns="*"):
        where, args = self._where(eq, gte, lte)
        sql = f"select {columns} from {table}{where}"
        if order:
            sql += f" order by {order}" + (" desc" if desc else "")
        if limit:
            sql += f" limit {int(limit)}"
        with self.lock:
            rows = [dict(r) for r in self.db.execute(sql, args)]
        for r in rows:
            for k in JSON_COLS & r.keys():
                if r[k] is not None:
                    r[k] = json.loads(r[k])
        return rows

    def insert(self, table, rows, conflict=None, keys=None) -> int:
        """conflict: None (error), 'ignore' or 'update' (on the given key columns). Returns rows written."""
        if not rows:
            return 0
        rows = [_enc(r) for r in rows]
        cols = list(rows[0])
        sql = f"insert into {table}({','.join(cols)}) values({','.join('?' * len(cols))})"
        if conflict == "ignore":
            sql += " on conflict do nothing"
        elif conflict == "update":
            sql += f" on conflict({keys}) do update set " + ",".join(f"{c}=excluded.{c}" for c in cols)
        with self.lock, self.db:
            before = self.db.total_changes
            self.db.executemany(sql, [[r[c] for c in cols] for r in rows])
            return self.db.total_changes - before

    def update(self, table, eq, values):
        values = _enc(values)
        where, args = self._where(eq, None, None)
        with self.lock, self.db:
            self.db.execute(f"update {table} set {','.join(k + '=?' for k in values)}{where}", [*values.values(), *args])

    def delete(self, table, eq):
        where, args = self._where(eq, None, None)
        assert where, "refusing unfiltered delete"
        with self.lock, self.db:
            self.db.execute(f"delete from {table}{where}", args)


class SupabaseStore:
    """Server-side only: uses the service-role key, which must never reach the browser."""

    def __init__(self, url: str, service_key: str, opener=urllib.request.urlopen):
        self.base, self.key, self.opener = url.rstrip("/") + "/rest/v1/", service_key, opener

    def _call(self, method, table, query=(), body=None, prefer=None):
        url = self.base + table + ("?" + urllib.parse.urlencode(query) if query else "")
        headers = {"apikey": self.key, "Authorization": f"Bearer {self.key}", "Content-Type": "application/json"}
        if prefer:
            headers["Prefer"] = prefer
        data = None if body is None else json.dumps(body).encode()
        with self.opener(urllib.request.Request(url, data=data, headers=headers, method=method), timeout=30) as res:
            raw = res.read()
        return json.loads(raw) if raw else []

    @staticmethod
    def _filters(eq=None, gte=None, lte=None):
        return [(k, f"{op}.{v}") for op, d in (("eq", eq), ("gte", gte), ("lte", lte)) for k, v in (d or {}).items()]

    def select(self, table, eq=None, gte=None, lte=None, order=None, desc=False, limit=None, columns="*"):
        query = self._filters(eq, gte, lte) + [("select", columns)]
        if order:
            query.append(("order", order + (".desc" if desc else ".asc")))
        out = []
        while True:  # PostgREST caps responses at 1000 rows by default
            page = min(1000, limit - len(out)) if limit else 1000
            got = self._call("GET", table, query + [("limit", page), ("offset", len(out))])
            out += got
            if len(got) < page or (limit and len(out) >= limit):
                return out

    def insert(self, table, rows, conflict=None, keys=None) -> int:
        prefer, query, n = "return=representation", [], 0
        if conflict:
            prefer += f",resolution={'ignore' if conflict == 'ignore' else 'merge'}-duplicates"
            if keys:
                query = [("on_conflict", keys)]
        for i in range(0, len(rows), 500):
            n += len(self._call("POST", table, query, rows[i:i + 500], prefer))
        return n

    def update(self, table, eq, values):
        self._call("PATCH", table, self._filters(eq), values)

    def delete(self, table, eq):
        assert eq, "refusing unfiltered delete"
        self._call("DELETE", table, self._filters(eq))
