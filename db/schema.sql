-- bkk-signals database schema (Postgres / Supabase)
-- Stores small rows only (no images) so the Supabase free tier (500 MB) lasts.

create table if not exists junctions (
  id              bigserial primary key,
  name_th         text,
  name_en         text,
  lat             double precision not null,
  lon             double precision not null,
  osm_node_ids    bigint[] not null default '{}',
  control_type    text not null default 'unknown'
                  check (control_type in ('fixed', 'adaptive', 'unknown')),
  corridor        text,
  created_at      timestamptz not null default now()
);

create table if not exists approaches (
  id              bigserial primary key,
  junction_id     bigint not null references junctions(id) on delete cascade,
  bearing_deg     real,                 -- direction of travel into the junction
  road_name       text,
  has_countdown   boolean
);

create table if not exists cameras (
  id                  bigserial primary key,
  source              text not null check (source in ('longdo', 'bma', 'other')),
  source_id           text not null,
  name                text,
  lat                 double precision,
  lon                 double precision,
  stream_url          text,
  stream_type         text check (stream_type in ('hls', 'mjpeg', 'still')),
  refresh_s           real,             -- measured, not assumed
  junction_id         bigint references junctions(id),
  approach_id         bigint references approaches(id),
  light_visible       boolean,          -- set by human review
  countdown_readable  boolean,          -- set by human review
  unique (source, source_id)
);

create table if not exists phase_events (
  id              bigserial primary key,
  approach_id     bigint not null references approaches(id) on delete cascade,
  from_colour     text not null check (from_colour in ('red', 'amber', 'green', 'off', 'unknown')),
  to_colour       text not null check (to_colour   in ('red', 'amber', 'green', 'off', 'unknown')),
  at              timestamptz not null, -- millisecond precision
  source          text not null check (source in ('camera', 'gps', 'manual')),
  confidence      real not null check (confidence between 0 and 1)
);
create index if not exists phase_events_approach_at on phase_events (approach_id, at desc);

create table if not exists cycle_plans (
  id              bigserial primary key,
  approach_id     bigint not null references approaches(id) on delete cascade,
  period          text not null,        -- e.g. 'weekday-07', 'sunday-18' (day type + hour)
  cycle_s         real not null,
  green_s         real not null,
  amber_s         real not null default 3,
  offset_s        real not null,        -- red->green moment, seconds after midnight mod cycle
  sample_count    int not null,
  spread_s        real not null,        -- robust spread of observed cycle lengths
  valid_from      timestamptz not null default now(),
  unique (approach_id, period, valid_from)
);

create table if not exists anomalies (
  id              bigserial primary key,
  junction_id     bigint not null references junctions(id) on delete cascade,
  starts_at       timestamptz not null,
  ends_at         timestamptz,
  kind            text not null check (kind in ('police_manual', 'adaptive', 'outage'))
);

create table if not exists holidays (
  day             date primary key,
  name            text not null,
  treat_as        text not null default 'sunday'
);

-- Accuracy sampling: ~1% of predictions are stored and later scored.
create table if not exists prediction_samples (
  id              bigserial primary key,
  approach_id     bigint not null references approaches(id) on delete cascade,
  made_at         timestamptz not null,
  predicted_colour text not null,
  predicted_change_at timestamptz,
  confidence      text not null check (confidence in ('high', 'medium', 'none')),
  observed_change_at  timestamptz       -- filled in when the camera sees it
);
