#!/usr/bin/env bash
# Applies database/schema.sql to a throwaway PostgreSQL with a minimal Supabase stub and checks security rules.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$(dirname "$(ls /usr/lib/postgresql/*/bin/initdb 2>/dev/null | head -1 || command -v initdb)")"
DIR="$(mktemp -d)"; chmod 755 "$DIR"
AS() { if [ "$(id -u)" = 0 ]; then su nobody -s /bin/bash -c "$*"; else bash -c "$*"; fi; }
mkdir "$DIR/pg"; cp "$ROOT/database/schema.sql" "$DIR/schema.sql"; chmod 644 "$DIR/schema.sql"
[ "$(id -u)" = 0 ] && chown nobody "$DIR/pg"
trap 'AS "$BIN/pg_ctl -D $DIR/pg/data stop -m immediate" >/dev/null 2>&1 || true; rm -rf "$DIR"' EXIT
cd "$DIR"
AS "$BIN/initdb -D $DIR/pg/data -U postgres -A trust" >/dev/null
AS "$BIN/pg_ctl -D $DIR/pg/data -o '-k $DIR/pg -p 54329 -c listen_addresses=' -l $DIR/pg/log start" >/dev/null
Q() { psql -h "$DIR/pg" -p 54329 -U postgres -v ON_ERROR_STOP=1 -qtA "$@"; }
Q <<'SQL'
create role anon; create role authenticated; create role service_role bypassrls;
grant usage on schema public to anon, authenticated, service_role;
create schema auth; grant usage on schema auth to authenticated;
create table auth.users(id uuid primary key, email text);
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('request.uid', true),'')::uuid $$;
SQL
Q -f schema.sql >/dev/null; Q -f schema.sql >/dev/null   # must be re-runnable
Q <<'SQL'
insert into auth.users values ('00000000-0000-0000-0000-000000000001','a@x.io'),('00000000-0000-0000-0000-000000000002','b@x.io');
insert into assets values ('A:demo','A','demo','A',1);
set role service_role;
insert into predictions values ('p1','A:demo','1m',60,0,0,'WAIT','WAIT',null,null,null,'none','demo','live','{}');
insert into audit_logs values ('l1',0,null,'x','y');
SQL
fail() { echo "FAIL: $1"; exit 1; }
deny() { if Q -c "$2" >/dev/null 2>&1; then fail "$1"; fi; echo "ok  $1"; }
U="set role authenticated; set request.uid='00000000-0000-0000-0000-000000000001';"
[ "$(Q -c "select count(*) from profiles where role='viewer'")" = 2 ] || fail "profile trigger"; echo "ok  new users become viewers"
[ "$(Q -c "$U select count(*) from predictions")" = 1 ] || fail "read"; echo "ok  signed-in user reads predictions"
[ "$(Q -c "$U select count(*) from profiles")" = 1 ] || fail "own profile only"; echo "ok  user sees only own profile"
deny "anon cannot read" "set role anon; select * from predictions"
deny "user cannot insert predictions" "$U insert into predictions(id,model_version) values('z','n')"
deny "user cannot make self admin" "$U update profiles set role='admin'"
deny "user cannot read audit logs" "$U select * from audit_logs"
deny "user cannot read model artifacts" "$U select artifact from model_versions"
deny "user cannot read settings" "$U select * from admin_settings"
deny "backend cannot edit a prediction" "set role service_role; update predictions set direction='BULLISH'"
deny "backend cannot delete a prediction" "set role service_role; delete from predictions"
deny "impossible OHLC rejected" "insert into market_candles values('A:demo','1m',60,2,1,1,2,null,'demo','x')"
echo "All database checks passed"
