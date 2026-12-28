-- Run this in Supabase SQL Editor before starting the backend.
create extension if not exists pgcrypto;
create extension if not exists postgis;

create table if not exists environmental_observations (
  id uuid primary key default gen_random_uuid(), latitude double precision not null, longitude double precision not null,
  district text, state text, soil_moisture_surface double precision, soil_moisture_rootzone double precision,
  rainfall_rate double precision, rainfall_accumulation double precision, elevation double precision, slope double precision,
  observation_time timestamptz not null, data_source text not null, location geography(point,4326)
    generated always as (st_setsrid(st_makepoint(longitude, latitude), 4326)::geography) stored,
  created_at timestamptz not null default now(), unique(latitude, longitude, observation_time, data_source)
);
create index if not exists environmental_observations_location_idx on environmental_observations using gist(location);
create table if not exists landslide_events (
  id uuid primary key default gen_random_uuid(), latitude double precision not null, longitude double precision not null,
  district text, state text, event_date date, description text, source text not null, verification_status text not null,
  location geography(point,4326) generated always as (st_setsrid(st_makepoint(longitude, latitude),4326)::geography) stored,
  created_at timestamptz not null default now(), unique(latitude, longitude, event_date, source)
);
create index if not exists landslide_events_location_idx on landslide_events using gist(location);
create table if not exists landslide_reference_records (
  id uuid primary key default gen_random_uuid(), source_file text not null, row_number integer not null,
  data jsonb not null, state text, district text, latitude double precision, longitude double precision,
  location_precision text, created_at timestamptz not null default now(),
  unique(source_file, row_number)
);
create index if not exists landslide_reference_records_state_idx on landslide_reference_records(state);
create table if not exists landslide_signs (
  id integer primary key, crack text not null, description text not null, image_url text
);
create table if not exists landslide_predictions (
  id uuid primary key default gen_random_uuid(), latitude double precision not null, longitude double precision not null,
  district text, state text, probability double precision not null check(probability between 0 and 1), risk_level text not null,
  model_version text not null, data_quality text not null, prediction_time timestamptz not null,
  location geography(point,4326) generated always as (st_setsrid(st_makepoint(longitude, latitude),4326)::geography) stored,
  created_at timestamptz not null default now()
);
create index if not exists landslide_predictions_location_idx on landslide_predictions using gist(location);
create table if not exists satellite_observations (
  id uuid primary key default gen_random_uuid(), satellite_name text not null, dataset_name text not null,
  latitude double precision not null, longitude double precision not null, acquisition_date timestamptz,
  polarization text, change_indicator jsonb, processing_status text not null, source_metadata jsonb,
  location geography(point,4326) generated always as (st_setsrid(st_makepoint(longitude, latitude),4326)::geography) stored,
  created_at timestamptz not null default now()
);
create index if not exists satellite_observations_location_idx on satellite_observations using gist(location);
create table if not exists district_risk (
  id uuid primary key default gen_random_uuid(), district_name text not null, state text not null,
  average_probability double precision, risk_level text, rainfall_summary jsonb, soil_moisture_summary jsonb,
  landslide_count integer not null default 0, observation_time timestamptz not null, model_version text,
  created_at timestamptz not null default now(), unique(district_name, state, observation_time)
);
create table if not exists alerts (
  id uuid primary key default gen_random_uuid(), district text, state text, alert_type text not null,
  severity text not null, message text not null, prediction_id uuid references landslide_predictions(id),
  status text not null default 'active', latitude double precision, longitude double precision, radius_km double precision,
  source text, created_at timestamptz not null default now()
);
create table if not exists user_profiles (
  id uuid primary key references auth.users(id) on delete cascade, email text unique not null,
  full_name text, role text not null default 'district_user' check (role in ('admin', 'district_user')),
  district text, state text, location text, latitude double precision, longitude double precision,
  phone text, email_verified boolean not null default false, created_at timestamptz not null default now()
);
create table if not exists login_otp_challenges (
  user_id uuid primary key references auth.users(id) on delete cascade,
  challenge_id uuid not null unique, email text not null, code_hash text not null,
  session_ciphertext text not null, attempts integer not null default 0,
  expires_at timestamptz not null, last_sent timestamptz not null
);
create table if not exists messages (
  id uuid primary key default gen_random_uuid(), user_id uuid references user_profiles(id) on delete cascade,
  alert_id uuid references alerts(id) on delete set null, title text not null, body text, channel text, status text,
  is_read boolean not null default false, created_at timestamptz not null default now()
);
create table if not exists reports (
  id uuid primary key default gen_random_uuid(), user_id uuid references user_profiles(id) on delete cascade,
  category text not null, description text, location text not null, latitude double precision not null, longitude double precision not null,
  status text not null default 'pending', created_at timestamptz not null default now()
);
create table if not exists media (
  id uuid primary key default gen_random_uuid(), report_id uuid references reports(id) on delete cascade,
  kind text, filename text, mime text, size bigint, created_at timestamptz not null default now()
);
create or replace function public.handle_new_auth_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.user_profiles (id, email, full_name, location, email_verified)
  values (
    new.id,
    new.email,
    nullif(new.raw_user_meta_data ->> 'name', ''),
    nullif(new.raw_user_meta_data ->> 'location', ''),
    new.email_confirmed_at is not null
  )
  on conflict (id) do update set email = excluded.email;
  return new;
end;
$$;
drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_auth_user();

create or replace function public.is_admin()
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.user_profiles
    where id = (select auth.uid()) and role = 'admin'
  );
$$;

alter table environmental_observations enable row level security;
alter table landslide_events enable row level security;
alter table landslide_reference_records enable row level security;
alter table landslide_signs enable row level security;
alter table landslide_predictions enable row level security;
alter table satellite_observations enable row level security;
alter table district_risk enable row level security;
alter table alerts enable row level security;
alter table reports enable row level security;
alter table media enable row level security;
alter table messages enable row level security;
alter table user_profiles enable row level security;
alter table login_otp_challenges enable row level security;

drop policy if exists "admin read environmental observations" on environmental_observations;
create policy "admin read environmental observations" on environmental_observations for select using (public.is_admin());
drop policy if exists "admin read landslide events" on landslide_events;
create policy "admin read landslide events" on landslide_events for select using (public.is_admin());
drop policy if exists "admin read landslide reference records" on landslide_reference_records;
create policy "admin read landslide reference records" on landslide_reference_records for select using (public.is_admin());
drop policy if exists "admin read landslide signs" on landslide_signs;
create policy "admin read landslide signs" on landslide_signs for select using (public.is_admin());
drop policy if exists "admin read landslide predictions" on landslide_predictions;
create policy "admin read landslide predictions" on landslide_predictions for select using (public.is_admin());
drop policy if exists "admin read satellite observations" on satellite_observations;
create policy "admin read satellite observations" on satellite_observations for select using (public.is_admin());
drop policy if exists "admin read district risk" on district_risk;
create policy "admin read district risk" on district_risk for select using (public.is_admin());
drop policy if exists "admin read alerts" on alerts;
create policy "admin read alerts" on alerts for select using (public.is_admin());
drop policy if exists "admin read reports" on reports;
create policy "admin read reports" on reports for select using (public.is_admin());
drop policy if exists "admin read media" on media;
create policy "admin read media" on media for select using (public.is_admin());
drop policy if exists "admin read messages" on messages;
create policy "admin read messages" on messages for select using (public.is_admin());
drop policy if exists "profile read self" on user_profiles;
create policy "profile read self" on user_profiles for select using (id = (select auth.uid()) or public.is_admin());

-- Writes are performed by the trusted backend service-role client, which bypasses RLS.
grant select, insert, update, delete on table
  public.alerts,
  public.district_risk,
  public.environmental_observations,
  public.landslide_events,
  public.landslide_predictions,
  public.landslide_reference_records,
  public.landslide_signs,
  public.media,
  public.messages,
  public.reports,
  public.satellite_observations,
  public.user_profiles,
  public.login_otp_challenges
to service_role;
