CREATE table if not exists public.login_otp_challenges (
  user_id uuid primary key references auth.users(id) on delete cascade,
  challenge_id uuid not null unique,
  email text not null,
  code_hash text not null,
  session_ciphertext text not null,
  attempts integer not null default 0,
  expires_at timestamptz not null,
  last_sent timestamptz not null
);

alter table public.login_otp_challenges enable row level security;

grant select, insert, update, delete
on table public.login_otp_challenges
to service_role;
