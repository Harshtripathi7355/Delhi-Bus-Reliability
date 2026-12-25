# dilli-bus-pulse: Delhi Bus Reliability Tracker

Delhi's buses broadcast their GPS position every 30 seconds. Nobody publishes what that says about
**how long you actually wait**. This project records the live feed, reconstructs where each bus went,
and scores every route on the wait it really delivers.

> **The headline:** across **1,259 route directions** (748 distinct bus numbers) and **7.0 million
> measured gaps between buses at named stops**, a passenger waits **1.86× longer** than the same
> buses evenly spaced would require. **10.4%** of gaps are under two minutes — buses arriving in
> pairs — while **26.8%** are over half an hour.
>
> The **evening peak is the worst band** at 1.96×, the early morning the evenest at 1.69×. An
> earlier version of this README said the opposite, on a fifth of the data: see
> [docs/findings.md](docs/findings.md) §2 for what moved and why a thin sample said what it did.
>
> Built on **156 hours** of recorded feed over eleven service days, four of them complete.
> A route's day-to-day *ranking* reproduces (Spearman 0.54–0.83 by band); its exact minutes move
> about 45%. Full numbers and caveats: **[docs/findings.md](docs/findings.md)**.

## What it looks like

There is no hosted demo. The app reads the DuckDB warehouse next to it — 728 MB, too big to ship
to a free host — so it runs locally with `uv run streamlit run app\streamlit_app.py`. The shots
below are the real app on all 156 recorded hours. Three of the four tabs need nothing but the
warehouse; **Live map** is the exception and wants the stream tier up (`docker compose up -d`
plus the Spark job), so it is not shown here.

### Route report card — "when is this bus worth waiting for?"

Pick a route direction and the app scores each time band on what a passenger actually waits.
**764UP**, Bahadurgarh to south Delhi, is evenest in the evening peak (score 57.5, 8.8 min) and
worst at night (32.0, 18.6 min) — nearly the reverse of the city-wide pattern, which is why the
leaderboards are read per band rather than per route. Every row is rolled up over the whole
band-days the route was seen on, and **Days** says how many stand behind it.

![Route report card for 764UP: five time bands, evening peak best at score 57.5, night worst at 32.0](docs/img/01-route-card.png)

### Where on the route the waiting happens

The same route, stop by stop, one line per time band. The wait is not spread evenly along it: the
night line sits near 23 minutes through the middle of the route and the midday line climbs steadily
from km 9 to km 25, where **Palam Airport Bypass** is the worst stop on the route at 40.0 min. A
break in a line is a stop with too few crossings, or one the route passes twice too closely to tell
apart.

![Wait in minutes against km from the start of route 764UP, one line per time band](docs/img/02-where-waiting.png)

### The route, as the buses actually drive it

The path comes from the static feed's `shapes.txt`, and the recorded positions sit a median **11 m**
from it with **97% within 150 m** — the one number in this project checked against something other
than its own output.

![Route 764UP drawn on a map of Delhi, 39.7 km from Bahadurgarh to south Delhi](docs/img/03-route-map.png)

### Leaderboards — the best and worst of a time band

Evening peak, limited to routes with at least 1,000 measured headways on at least 3 days. The
spread is wide and real: **78DOWN** scores 65.2 on a 4.1-minute typical gap and a 5.5-minute wait,
while **33AUP** scores 8.2 — a 28-minute gap and a **34.8-minute** wait on the same evenings.

![Evening peak leaderboard: 78DOWN most reliable at 65.2, 33AUP least at 8.2](docs/img/04-leaderboard.png)

---

## Three things the feed turned out to be hiding

Profiling came before the pipeline, and it changed the design three times
([docs/data_profile.md](docs/data_profile.md)):

1. **There is no timetable.** Every trip is `schedule_relationship = ADDED`, and `start_time` is
   written as the bus starts moving (median 14 s before its first sighting). So Excess Wait Time,
   on-time performance and "ghost trips" are not computable from this feed, and the project measures
   *observed* reliability instead of inventing a schedule to compare against.
2. **`route_id` is a direction, not a route — and the pairing cannot be guessed.** Ids looked like
   they came in (odd, odd+1) pairs, so for weeks the project inferred the physical route
   arithmetically. When the static feed arrived it showed 102A's two directions are ids **1 and 4**,
   and that the inference merged unrelated routes in **470 of 2,103** groups. Routes are now named
   from `routes.txt`, and [docs/route_identity.md](docs/route_identity.md) records what the guess
   cost: paths from merged groups were wrong eight times as often.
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
| [`analytics/static_gtfs.py`](analytics/static_gtfs.py) | **Loads the static feed** — routes, stops, trips, shapes and 2.7M stop_times — and gives every route its real name and direction |
| [`analytics/route_shapes.py`](analytics/route_shapes.py) | **The official route paths**, and how far the observed buses stray from them |
| [`analytics/route_geometry.py`](analytics/route_geometry.py) | Builds a route's path from observed trajectories — now a fallback, and the check on the official shapes |
| [`analytics/crossings.py`](analytics/crossings.py) | **Linear referencing**: interpolates when each bus passed each point on its route |
| [`analytics/dbt/`](analytics/dbt/models) | Headways → Average Wait Time → the route report card, with tests |
| [`app/streamlit_app.py`](app/streamlit_app.py) | Report cards, leaderboards, and the method's limits stated plainly |

### The route paths

The realtime feed gives positions but no route shapes, so for most of this project's life the paths
were derived from the buses themselves ([`analytics/route_geometry.py`](analytics/route_geometry.py)).
The static feed now ships 3,498 official shapes, so they are read instead
([`analytics/route_shapes.py`](analytics/route_shapes.py)) — and, usefully, the old derivation can
finally be checked:

- **The observed positions sit a median 10.5 m from the official path**, with 1,992 of 2,466
  observed routes fitting well enough to measure on. This is the only number in the project validated against
  something other than its own output.
- **The derivation had been working.** For the 753 routes both methods rate good, the derived path
  sits a median **12.6 m** from the official one and 84.6% are within 50 m.
- **But 10% were badly wrong, and two thirds of those came from the broken route pairing** — a path
  built from two different routes' trajectories is a line through neither. The derived geometry is
  kept only for the observed routes the static feed does not name.
- **Where a path passes close to itself, the reference points are flagged and dropped.** A loop or an
  out-and-back makes projection ambiguous: the same spot maps to two distances along the route. Those
  points are found from the geometry alone, before any position is projected. On the official shapes
  they are **2.0%** of points, down from 6.5% on the derived ones — much of that flagging had been
  derived paths doubling back through two merged routes, not real loops. The app's route map greys
  them, so a reader can see where the numbers stop.
- **The interpolation was held to account by dropping fixes.** Recomputing crossing times from
  every second fix and comparing with the full-density answer gives a **median error of 1.8 s**, with
  **98.8% within 30 s**, over 59,992 crossings. Against a median headway of about 14 minutes that is
  noise ([docs/validation.md](docs/validation.md)). Measuring at real stops rather than at 500 m
  points also shrank what the ambiguity flag is worth: it used to account for 68% of the error tail
  and now accounts for **9.2%**, because a real stop is rarely placed where a route doubles back.
- **Waits are measured at the real stops.** The static feed's 6,862 stops are placed on these same
  paths (`analytics/route_stops.py`): a stop sits a median 5 m from its route's line, and the
  scheduled stop order agrees with the geometry on 99.5% of routes. The ten routes where it does
  not fall back to a point every 500 m.
- The 500 m stand-in they replaced had been **almost exactly right** — real stops sit a median
  492 m apart, and every headline figure moved by less than its own rounding when the switch was
  made (findings.md section 7). What the switch bought is a name: "the longest evening wait on
  729UP is at Air Force HQ / Subroto Park", not "at km 7.5".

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
| 0 | Feed access, recorder, profiling | ✅ 57.7M fixes over 156 h, profile written |
| 1 | Kafka ingestion + replay | ✅ 5,652 records at ~6,200 rec/s, keyed over 6 partitions |
| 2 | Spark Structured Streaming | ✅ 2,398 silver rows, 0 duplicates, 64 rejects in the DLQ, rerun against the same checkpoint added nothing |
| 3 | Route geometry, crossings, dbt marts | ✅ 1,992 official paths, 9.3M crossings at real stops, 52 dbt nodes green |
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
