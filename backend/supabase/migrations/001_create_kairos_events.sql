-- Migration 001: Create public.kairos_events table for Supabase Realtime Pub/Sub
create table if not exists public.kairos_events (
  id uuid primary key default gen_random_uuid(),
  correlation_id text,
  vault text not null check (vault in ('personal', 'career')),
  topic text not null,
  source text not null,
  spoken_summary text not null,
  full_body text,
  created_at timestamptz not null default now()
);

create index if not exists idx_kairos_events_vault_topic_created
  on public.kairos_events (vault, topic, created_at desc);

alter publication supabase_realtime add table public.kairos_events;
alter table public.kairos_events enable row level security;

create policy "Allow authenticated read on personal events"
  on public.kairos_events
  for select
  to authenticated
  using (vault = 'personal');
