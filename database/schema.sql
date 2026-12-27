-- Quotex AI Intelligence: Supabase PostgreSQL schema. Run once in the Supabase SQL editor.
-- Times are UTC epoch seconds. All writes go through the backend (service_role); browsers are read-only at most.

create table if not exists public.profiles(
  id uuid primary key references auth.users(id) on delete cascade,
  email text unique not null,
  role text not null default 'viewer' check (role in ('viewer','analyst','admin')),
  created_at bigint default extract(epoch from now())::bigint);
create table if not exists public.data_sources(
  id text primary key, name text, kind text, description text, enabled smallint default 1);
create table if not exists public.assets(
  id text primary key, symbol text not null,
  market_type text not null check (market_type in ('quotex_otc','forex','demo')),
  name text, enabled smallint default 1, unique(symbol, market_type));
create table if not exists public.market_candles(
  asset_id text references public.assets(id), timeframe text, time bigint,
  open double precision not null, high double precision not null, low double precision not null,
  close double precision not null, volume double precision,
  source text not null, quality text not null,
  primary key(asset_id, timeframe, time),
  check (high >= greatest(open, close, low) and low <= least(open, close)));
create table if not exists public.candle_patterns(
  asset_id text references public.assets(id), timeframe text, time bigint, name text, bias smallint,
  primary key(asset_id, timeframe, time, name));
create table if not exists public.indicator_values(
  asset_id text references public.assets(id), timeframe text, time bigint, data jsonb,
  primary key(asset_id, timeframe, time));
create table if not exists public.model_versions(
  id text primary key, asset_id text references public.assets(id), timeframe text, algorithm text,
  metrics jsonb, has_edge smallint, artifact text, trained_through bigint, created_at bigint, active smallint);
create table if not exists public.predictions(
  id text primary key, asset_id text references public.assets(id), timeframe text, target_time bigint,
  input_candle_time bigint, created_at bigint, category text, direction text,
  probability_up double precision check (probability_up between 0 and 1),
  confidence double precision, strength double precision, model_version text not null,
  data_source text, mode text, details jsonb,
  unique(asset_id, timeframe, target_time, model_version));
create table if not exists public.prediction_outcomes(
  prediction_id text primary key references public.predictions(id),
  actual_direction text, correct smallint, resolved_at bigint);
create table if not exists public.backtest_results(
  id text primary key, asset_id text references public.assets(id), timeframe text,
  created_at bigint, params jsonb, results jsonb);
create table if not exists public.admin_settings(key text primary key, value jsonb);
create table if not exists public.audit_logs(
  id text primary key, created_at bigint, user_id text, action text, detail text);

create index if not exists ix_pred on public.predictions(asset_id, timeframe, target_time);
create index if not exists ix_pred_created on public.predictions(created_at desc);
create index if not exists ix_models on public.model_versions(asset_id, timeframe, active);
create index if not exists ix_logs on public.audit_logs(created_at desc);

-- Saved predictions and outcomes can never be edited or deleted, even by the backend.
create or replace function public.reject_change() returns trigger language plpgsql as
$$ begin raise exception '% is append-only', tg_table_name; end $$;
drop trigger if exists predictions_immutable on public.predictions;
create trigger predictions_immutable before update or delete on public.predictions
  for each row execute function public.reject_change();
drop trigger if exists outcomes_immutable on public.prediction_outcomes;
create trigger outcomes_immutable before update or delete on public.prediction_outcomes
  for each row execute function public.reject_change();

-- Every new auth user starts as a viewer.
create or replace function public.handle_new_user() returns trigger language plpgsql security definer set search_path = public as
$$ begin insert into public.profiles(id, email) values (new.id, lower(new.email)) on conflict do nothing; return new; end $$;
drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created after insert on auth.users for each row execute function public.handle_new_user();

-- Row Level Security: deny by default, then allow narrow reads for signed-in users.
do $$ declare t text; begin
  foreach t in array array['profiles','data_sources','assets','market_candles','candle_patterns','indicator_values',
    'model_versions','predictions','prediction_outcomes','backtest_results','admin_settings','audit_logs'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('revoke all on public.%I from anon, authenticated', t);
    execute format('grant all on public.%I to service_role', t);
  end loop;
  foreach t in array array['data_sources','assets','market_candles','candle_patterns','indicator_values',
    'predictions','prediction_outcomes','backtest_results'] loop
    execute format('grant select on public.%I to authenticated', t);
    execute format('drop policy if exists read_signed_in on public.%I', t);
    execute format('create policy read_signed_in on public.%I for select to authenticated using (true)', t);
  end loop;
end $$;
grant select on public.profiles to authenticated;
drop policy if exists read_own_profile on public.profiles;
create policy read_own_profile on public.profiles for select to authenticated using (id = auth.uid());
-- model_versions, admin_settings and audit_logs have no client policy: backend only.

-- Make yourself admin AFTER creating your user in Authentication > Users:
-- update public.profiles set role = 'admin' where email = 'you@example.com';
