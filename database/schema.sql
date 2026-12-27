-- Run this in Supabase SQL Editor before starting the backend.
create extension if not exists pgcrypto;
create extension if not exists postgis;

create table if not exists app_users (
  id uuid primary key default gen_random_uuid(), email text unique not null,
  password_hash text not null, name text, phone text unique, location text, latitude double precision,
  longitude double precision, verified boolean not null default false, created_at timestamptz not null default now()
);
create table if not exists otps (
  email text primary key references app_users(email) on delete cascade, code_hash text not null,
  expires_at timestamptz not null, attempts integer not null default 0, last_sent timestamptz not null
);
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
create table if not exists messages (
  id uuid primary key default gen_random_uuid(), user_id uuid references app_users(id) on delete cascade,
  alert_id uuid references alerts(id) on delete set null, title text not null, body text, channel text, status text,
  is_read boolean not null default false, created_at timestamptz not null default now()
);
create table if not exists reports (
  id uuid primary key default gen_random_uuid(), user_id uuid references app_users(id) on delete cascade,
  category text not null, description text, location text not null, latitude double precision not null, longitude double precision not null,
  status text not null default 'pending', created_at timestamptz not null default now()
);
create table if not exists media (
  id uuid primary key default gen_random_uuid(), report_id uuid references reports(id) on delete cascade,
  kind text, filename text, mime text, size bigint, created_at timestamptz not null default now()
);
create table if not exists user_profiles (
  id uuid primary key references auth.users(id) on delete cascade, full_name text, role text not null default 'user',
  district text, state text, created_at timestamptz not null default now()
);

alter table environmental_observations enable row level security;
alter table landslide_events enable row level security;
alter table landslide_reference_records enable row level security;
alter table landslide_predictions enable row level security;
alter table satellite_observations enable row level security;
alter table district_risk enable row level security;
alter table alerts enable row level security;
alter table app_users enable row level security;
alter table otps enable row level security;
alter table reports enable row level security;
alter table media enable row level security;
alter table messages enable row level security;
alter table user_profiles enable row level security;

create policy "public read environmental observations" on environmental_observations for select using (true);
create policy "public read verified landslides" on landslide_events for select using (verification_status = 'verified');
create policy "public read predictions" on landslide_predictions for select using (true);
create policy "public read district risk" on district_risk for select using (true);
create policy "public read active alerts" on alerts for select using (status = 'active');
create policy "public read verified reports" on reports for select using (status = 'verified');
-- All inserts/updates/deletes are performed only by the backend service-role client,
-- which bypasses RLS. Do not add broad anon write policies.
