-- AgentBlack Vault — Supabase Schema
-- Run this once in your Supabase Dashboard -> SQL Editor.

create table if not exists public.vault_meta (
  id text primary key,
  salt_b64 text not null,
  pin_hash text not null,
  vault_version text not null default '1.0',
  created_at text not null
);

create table if not exists public.vault_entries (
  id text primary key,
  user_key text not null default 'primary_user',
  name text not null,
  category text not null,
  platform text not null,
  email text not null default '',
  username text not null default '',
  recovery_email text not null default '',
  has_2fa boolean not null default false,
  has_recovery_email boolean not null default false,
  has_backup_codes boolean not null default false,
  has_phone boolean not null default false,
  has_gmail_api boolean not null default false,
  notes text not null default '',
  security_score integer not null default 0,
  created_at text not null,
  updated_at text not null,
  password_enc text not null default '',
  phone_enc text not null default '',
  backup_codes_enc text not null default '',
  gmail_api_key_enc text not null default ''
);

-- Recommended if using SUPABASE_SECRET_KEY (sb_secret_...) in .env:
--   alter table public.vault_meta enable row level security;
--   alter table public.vault_entries enable row level security;
-- If you only configure the publishable key (sb_publishable_...) locally,
-- leave RLS disabled on these two tables so PostgREST can read/write them.

