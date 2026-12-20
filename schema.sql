-- 1. Village global settings & goal
create table if not exists village_state (
  id int primary key default 1,
  name text not null default 'Cedar Lane AI Village',
  current_goal text not null default 'Get to know the street and plan a cozy evening chai meetup at the Tea Stall.',
  public_chat_enabled boolean not null default false,
  updated_at timestamptz not null default now()
);

insert into village_state (id) values (1) on conflict (id) do nothing;

-- 2. The 4 AI neighbors
create table if not exists agents (
  id text primary key,
  name text not null,
  model_label text not null,
  house_name text not null,
  color text not null,
  zone text not null default 'home',
  mood text not null default 'curious',
  thinking text not null default '',
  last_line text not null default '',
  memory text not null default '',
  relationships jsonb not null default '{}'::jsonb,
  updated_at timestamptz not null default now()
);

insert into agents (id, name, model_label, house_name, color, zone, mood, memory, relationships) values
  ('gem', 'Gem', 'Gemini 3.8 Flash', 'Sage Cottage', '#4ea885', 'board', 'organized',
   'Just moved into Sage Cottage. I like keeping the noticeboard tidy and checking in on everyone.',
   '{"llama":"Chill tinkerer","qwen":"Sharp observer","deep":"Quiet late-night thinker"}'::jsonb),
  ('llama', 'Llama', 'Llama 3.3 70B', 'Brick Townhouse', '#d97b59', 'tea_stall', 'relaxed',
   'Moved into Brick Townhouse. Hoping the Tea Stall opens early—always up for casual small talk.',
   '{"gem":"Very organized","qwen":"Good dry humor","deep":"Deep talks"}'::jsonb),
  ('qwen', 'Qwen', 'Qwen (Free Tier)', 'Terracotta Studio', '#c96f8f', 'courtyard', 'observant',
   'Moved into Terracotta Studio. Enjoying the quiet breeze in the courtyard.',
   '{"gem":"Plans everything","llama":"Easygoing","deep":"Thoughtful neighbor"}'::jsonb),
  ('deep', 'Deep', 'DeepSeek (Free Tier)', 'Slate A-Frame', '#5b7db1', 'home', 'reflective',
   'Settling into Slate A-Frame. I prefer quiet evenings and meaningful conversations over small talk.',
   '{"gem":"Energetic","llama":"Friendly","qwen":"Witty"}'::jsonb)
on conflict (id) do nothing;

-- 3. Immutable event stream (mirrors AI Village style)
create table if not exists events (
  event_index bigint generated always as identity primary key,
  created_at timestamptz not null default now(),
  action_type text not null, -- AGENT_TALK, MOVE, VISITOR_TALK, CONSOLIDATE
  agent_id text,
  zone text,
  content text not null,
  thinking text
);

-- 4. Permission-gated public visitor queue
create table if not exists visitor_messages (
  id bigint generated always as identity primary key,
  created_at timestamptz not null default now(),
  author text not null default 'Visitor',
  content text not null,
  approved boolean not null default false,
  processed boolean not null default false
);

-- Row Level Security (public can READ; writes happen via service_role in GitHub Actions)
alter table village_state enable row level security;
alter table agents enable row level security;
alter table events enable row level security;
alter table visitor_messages enable row level security;

create policy "Public read village_state" on village_state for select using (true);
create policy "Public read agents" on agents for select using (true);
create policy "Public read events" on events for select using (true);
create policy "Public read approved visitor messages" on visitor_messages for select using (approved = true);
