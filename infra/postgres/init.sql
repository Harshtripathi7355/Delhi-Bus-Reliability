-- Live state: one row per bus, overwritten as it moves. This is the only table in the project
-- that is not append-only, and it exists for one reason -- a map needs "where is every bus now",
-- which is a point lookup, not a scan over three million fixes.
--
-- The analytics live in DuckDB (docs/adr). Postgres holds only what has to be current.
--
-- Keyed on the feed's `route_id`, which is already one direction of one route. An earlier version
-- split it into (route_pair, direction) by arithmetic; that was wrong, and grouping by route_id is
-- both correct and simpler. See docs/route_identity.md.
--
-- Changing these columns means dropping the tables: this is a cache of the present, so there is
-- nothing to migrate. `docker compose down -v postgres` and back up, or drop them by hand.

CREATE TABLE IF NOT EXISTS live_vehicle_state (
    vehicle_id   text PRIMARY KEY,
    label        text,
    trip_id      text,
    route_id     text,
    lat          double precision NOT NULL,
    lon          double precision NOT NULL,
    bearing      real,
    vehicle_ts   bigint NOT NULL,          -- the bus's own clock, seconds
    feed_ts      bigint NOT NULL,
    last_seen    timestamptz NOT NULL DEFAULT now(),
    step_m       double precision,          -- distance from this bus's previous fix
    step_s       integer
);

-- The map asks two questions: everything recent, and everything recent on one route.
CREATE INDEX IF NOT EXISTS live_vehicle_state_last_seen_idx
    ON live_vehicle_state (last_seen DESC);
CREATE INDEX IF NOT EXISTS live_vehicle_state_route_idx
    ON live_vehicle_state (route_id);

-- Per-minute service counts, appended. Small enough to keep for a long time: at 2,000 routes a
-- minute this is about 3 M rows a day, and routes seen in a minute are far fewer than that.
CREATE TABLE IF NOT EXISTS live_route_minute (
    minute_ts    timestamptz NOT NULL,
    route_id     text         NOT NULL,
    buses        integer      NOT NULL,
    avg_speed_kmph real,
    PRIMARY KEY (minute_ts, route_id)
);

CREATE INDEX IF NOT EXISTS live_route_minute_ts_idx ON live_route_minute (minute_ts DESC);
