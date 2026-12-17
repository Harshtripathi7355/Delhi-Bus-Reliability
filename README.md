# dilli-bus-pulse: Delhi Bus Reliability Tracker

> **Stale as of 2026-12-17.** The static GTFS feed arrived and the route identity changed under these numbers; they were computed while unrelated routes were being averaged together. See [route_identity.md](docs/route_identity.md) and the table at the top of [NEXT_SESSION.md](docs/NEXT_SESSION.md) for the current figures.

Delhi's buses broadcast their GPS position every 30 seconds. Nobody publishes what that says about
**how long you actually wait**. This project records the live feed, reconstructs where each bus went,
and scores every route on the wait it really delivers.

> **The headline:** across **675 routes** and **480,038 measured gaps between buses**, a passenger
> waits **1.65× longer** than the same buses evenly spaced would require. **11.1%** of gaps are under
> two minutes — buses arriving in pairs — while **26.6%** are over half an hour.
>
> Full numbers and caveats: **[docs/findings.md](docs/findings.md)**.

## Three things the feed turned out to be hiding

Profiling came before the pipeline, and it changed the design three times
([docs/data_profile.md](docs/data_profile.md)):

1. **There is no timetable.** Every trip is `schedule_relationship = ADDED`, and `start_time` is
   written as the bus starts moving (median 14 s before its first sighting). So Excess Wait Time,
   on-time performance and "ghost trips" are not computable from this feed, and the project measures
   *observed* reliability instead of inventing a schedule to compare against.
2. **`route_id` is a direction, not a route.** Ids come in (odd, odd+1) pairs; 77.6% have such a
   sibling, and a pair's trips run the same corridor in opposite directions. Reporting per `route_id`
   would have double-counted every route in Delhi.
3. **The `speed` field is backwards.** It correlates **−0.50** with the speed implied by consecutive
   positions, and claims buses are fastest during the evening peak. Every speed here is derived from
   positions; the feed's own field is kept but never used.

## How it works

```
GTFS-RT feed ──poll 15s──> raw .pb.gz archive ──> bronze Parquet (per UTC hour)
      │                                                      │
      └──> Kafka (Redpanda) ──> Spark Structured Streaming    ├──> silver: deduped + cleaned fixes
                 │                  watermarked dedupe        │         (DuckDB, batch tier)
                 │                  stateful GPS checks       │
                 └── DLQ <──────────  rejects + reason        ▼
                                                      route geometry  (paths from GPS alone)
                                                              ▼
                                                      crossings  (linear referencing)
                                                              ▼
                                                      dbt: headways → wait time → report card
                                                              ▼
                                                      Streamlit report cards
```

**Stream and batch do different jobs on purpose.** The stream tier cleans and dedupes within seconds
of a fix arriving, because that is all it can do without the rest of a trip. Headways and wait times
need a whole trip in order, so they run in the batch tier. The cleaning rules are defined once per
tier and deliberately kept identical, so the two agree.

### The parts worth reading

| | |
|---|---|
| [`ingest/recorder.py`](ingest/recorder.py) | Polls every 15 s, skips unchanged feed headers, gzips to `date=/hour=` (UTC), heartbeats, backs off |
| [`ingest/replay.py`](ingest/replay.py) | Replays recorded snapshots into Kafka at N× real time, for tests and load |
| [`stream/process_positions.py`](stream/process_positions.py) | Watermarked dedupe, per-vehicle stateful GPS validation, rejects to a DLQ |
| [`analytics/silver.py`](analytics/silver.py) | Merges every recording source, dedupes fixes, applies the cleaning rules |
| [`analytics/route_geometry.py`](analytics/route_geometry.py) | **Builds each route's path from observed trajectories** — the feed ships no `shapes.txt` |
| [`analytics/crossings.py`](analytics/crossings.py) | **Linear referencing**: interpolates when each bus passed each point on its route |
| [`analytics/dbt/`](analytics/dbt/models) | Headways → Average Wait Time → the route report card, with tests |
| [`app/streamlit_app.py`](app/streamlit_app.py) | Report cards, leaderboards, and the method's limits stated plainly |

### Deriving the route paths

The feed gives positions but no route shapes and no stops, so both are derived from the buses:

- Each route direction's path is the **p80-length trip** of that direction, simplified. The longest
  trip is avoided on purpose: some trip ids are never closed and wander off to a depot.
- The fit is scored as the median distance from other trips' fixes to that line, **measured only
  inside the reference's extent** — a trip running past either end is longer, not wrong.
- **986 of 1,232 route directions came out clean: median fix-to-path distance 11.7 m, with 95% of
  fixes within 150 m.** About 21,300 km of route geometry, from GPS alone. The rest are marked `low`
  and excluded rather than guessed at.
- **Where a path passes close to itself, the reference points are flagged and dropped.** A loop or an
  out-and-back makes projection ambiguous: the same spot maps to two distances along the route. Those
  points are found from the geometry alone, before any position is projected — 6.5% of them.
- **The interpolation was held to account by dropping fixes.** Recomputing crossing times from
  every second fix and comparing with the full-density answer gives a **median error of 2.3 s**, with
  **96.4% within 30 s**, over 41,500 crossings. The flag above accounts for **68% of the error tail**:
  on the crossings the pipeline keeps, mean error falls from 9.4 s to 5.9 s and the share off by over
  a minute from 1.49% to 0.53% ([docs/validation.md](docs/validation.md)).
- Reference points every 500 m then stand in for stops. When static GTFS arrives, real stops project
  onto the same lines and nothing downstream changes.

## Running it

```powershell
uv sync
powershell -File scripts\setup_dbt.ps1     # dbt gets its own venv, see below
copy .env.example .env                     # then put your DTS_API_KEY in .env

# record
uv run python -m ingest.recorder --max-polls 3        # quick check
powershell -File scripts\start_recorder.ps1           # background; stop_recorder.ps1 to stop

# stream tier
docker compose up -d                                  # Redpanda + Console on :8080 + topics
uv run python -m ingest.replay --date 2026-12-14 --hours 20 --speed 10
docker compose --profile spark run --rm spark         # Kafka -> silver + DLQ

# batch tier
uv run python -m ingest.to_parquet                    # raw   -> bronze
uv run python -m analytics.silver                     # bronze -> silver
uv run python -m analytics.route_geometry             # route paths from GPS
uv run python -m analytics.crossings                  # linear referencing
scripts\run_dbt.ps1 build                              # headways, wait time, report card

# look at it
uv run streamlit run app\streamlit_app.py

# watch it
docker compose --profile observability up -d          # Prometheus :9090, Grafana :3000

# or let it run itself
docker compose --profile airflow up -d                # Airflow on :8081
```

### Watching it run

The recorder serves Prometheus metrics on `:9108` (the poller on `:9109`): polls by outcome, feed
age, vehicle count, snapshot size, records produced. `docker compose --profile observability up -d`
brings up Prometheus and Grafana with one dashboard already provisioned, at
<http://localhost:3000/d/dbp-pipeline> — no login. Four alert rules are loaded: a silent feed, a
stale feed, a collapsed vehicle count and sustained poll errors. Prometheus also scrapes Redpanda,
whose own per-topic produce counters are an independent check on the producer's.

The poller target reads as down unless the Kafka sink is running; that is expected, it is started
on demand.

### The live map

The streaming job upserts the newest fix of every bus into Postgres, and the app's first tab draws
them, highlighting buses within 250 m of another bus on the same route and direction. The upsert
refuses to go backwards, so replaying an old batch cannot move a bus to an older position.

The map hides standing buses by default, and that matters more than it sounds: on the overnight
replay, 580 live buses read as 66.6% bunched, and 54 of them were moving at all. Filtered to those,
bunching was 7.4%. A depot full of one route's buses is not bunching.

### Running it on a schedule

Four DAGs in [orchestration/dags](orchestration/dags), behind the `airflow` compose profile:

| DAG | when | what |
|---|---|---|
| `dbp_hourly_compaction` | every hour at :20 | raw snapshots → bronze Parquet for the closed hour |
| `dbp_daily_analytics` | 04:30 IST | silver → route paths → crossings → `dbt build` → the write-ups |
| `dbp_static_refresh` | 03:00 IST | fetch and validate the static GTFS zip, or skip when none is published |
| `dbp_weekly_report` | Mondays 06:00 IST | regenerate [docs/weekly_report.md](docs/weekly_report.md) from the marts |

It is one container running `airflow standalone` against SQLite — enough to schedule three DAGs on
a laptop and explicitly not a production setup. The repository is mounted at `/opt/project` and the
DAGs run its modules in place, so a task does exactly what the command in this README does. The
image carries the batch tier's dependencies and a separate virtualenv for dbt, for the same reason
the host has two.

`dbp_static_refresh` skips rather than succeeds while no schedule is published, because "there was
nothing to fetch" and "the schedule is up to date" are different things.

Recording for days on a laptop is awkward, so [docs/CLOUD_RECORDING.md](docs/CLOUD_RECORDING.md) runs
the recorder in a Claude Code cloud session and pushes one Parquet per hour to the
[`recordings`](../../tree/recordings) branch.

## What has been verified, and what has not

| Phase | | |
|---|---|---|
| 0 | Feed access, recorder, profiling | ✅ 3.64M fixes, profile written |
| 1 | Kafka ingestion + replay | ✅ 5,652 records at ~6,200 rec/s, keyed over 6 partitions |
| 2 | Spark Structured Streaming | ✅ 2,398 silver rows, 0 duplicates, 64 rejects in the DLQ, rerun against the same checkpoint added nothing |
| 3 | Route geometry, crossings, dbt marts | ✅ 986 paths, 588,431 crossings, 24 dbt nodes green, interpolation median error 2.3 s |
| 4 | Airflow + Prometheus/Grafana | ✅ 3 DAGs parse and run, Prometheus scraping, dashboard provisioned |
| 5 | Streamlit + findings | ✅ app with a live map, [findings](docs/findings.md), and a weekly auto-report |
| 6 | Load test, chaos test, deploy | CI ✅, the rest ⏳ |

Not done yet, and listed so nothing here overstates itself: no load test, no chaos tests,
and **no ground-truth validation** — the interpolation has
been checked against itself ([docs/validation.md](docs/validation.md)), but nobody has yet stood at
a bus stop with a notebook to check the inferred arrivals against reality, and that is the one check
that would catch an error the method and the feed share.

### Why dbt has its own environment

`dbt-core` and `gtfs-realtime-bindings` cannot be installed together: the GTFS bindings need
protobuf 7, and dbt needs protobuf 6 or older. Forcing them into one environment pulled dbt back to
1.7.9, which then crashed on Linux while writing its own log event. So dbt lives in `.venv-dbt` with
a current `dbt-core`, created by `scripts/setup_dbt.ps1` (or `.sh`), and `duckdb` is pinned to the
same major version on both sides so they read the same warehouse file.

## Data source and limits

Delhi Transport Stack (`delhi.transportstack.in`), dataset *Delhi Buses: GTFS-RT feed (DTC / DoT)*.
The key goes in an **`x-api-key` header** — the older `?key=` form no longer works. The feed carries
**cluster buses only**; DTC buses are listed as coming later. About 3,600 vehicles refreshing every
25 s is roughly **10–12M position events a day**, or 380 MB of gzipped raw snapshots.

Everything here rests on **one 12-hour recording** (2026-12-14, 14:30–02:30 IST). The pipeline is
built to run over however many days are on disk, and these numbers should be rerun over a longer
window before anyone quotes them as typical.
