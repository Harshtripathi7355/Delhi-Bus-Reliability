# Resume here

Working notes for whoever picks this up next. Updated 2026-12-17, ~07:40 IST.

## Where this stands

Everything is on the static feed's route identity, the operator's own route shapes, and — as of
2026-12-17 night — the **real stops**. 29 hours of feed over three service days. All documents are
current; no staleness banners remain. 52 dbt nodes green, 211 tests passing, CI green.

**Three results worth knowing:**

1. Unevenness rises monotonically through the day — 1.67x at dawn, 1.96x evening peak, **2.36x at
   night** — the opposite of what traffic would predict (`findings.md` section 2).
2. The night's route ranking does not reproduce between days (Spearman 0.21) while the evening
   peak's partly does (0.50), so night figures mean "nights are erratic", not "this route is bad at
   night" (`findings.md` section 6, `repeatability.md`).
3. Switching from 500 m reference points to real stops moved every headline figure by less than its
   own rounding, because real stops sit a median 492 m apart. The arbitrary guess had been right to
   within 1.6% (`findings.md` section 7).

**Open, and all of it needs the user or needs time** — see "Next, in order" below. The biggest
single gain left is more recording; the biggest single gap is that nobody has stood at a stop with
a notebook.

## First, 30 seconds of checks

```powershell
cd "D:\Harsh Tripathi\Delhi Bus Reliability"
type data\raw\_heartbeat.json                       # recorder alive? status should be "ok"
type data\raw\_errors.jsonl                         # every failed poll, if any
powershell -File scripts\start_recorder.ps1         # restart it if it died (it dies on sleep/reboot)
git log --oneline -3; git status --short
```

The recorder dies whenever the laptop sleeps or reboots and does not resume itself. Restarting is
always safe: it skips nothing and overwrites nothing.

`_errors.jsonl` is new as of 2026-12-17 evening and the running recorder predates it, so it will
not appear until the recorder next restarts. Before it existed a failed poll was written to the
heartbeat and then overwritten by the next success, which is why a run could report four errors
with no record of what any of them were.

## Where things stand

**All six phases of the plan are built.** Everything is pushed and CI is green.
The headline result is in [findings.md](findings.md); read [data_profile.md](data_profile.md)
before designing anything downstream.

Verified end to end: Redpanda ingestion; the Spark streaming job (dedupe, state, DLQ, and a
rerun against the same checkpoint adding nothing); the Postgres live-state upsert, including that
an older fix cannot move a bus backwards; 986 derived route paths; 588,431 crossings; 24 dbt nodes
green; the app rendering under `AppTest`; Prometheus scraping the recorder with the Grafana
dashboard provisioned from disk; and all four DAGs parsing in the Airflow container, with the
hourly compaction task actually run there. 93 tests, CI green.

All published numbers now cover 18 hours of feed over two stretches (2026-12-14 afternoon to
night, and 2026-12-17 overnight). `findings.md`, `data_profile.md`, the README and the app's
method tab were updated together and agree.

### Rebuild everything

```powershell
uv run python -m analytics.static_gtfs      # static GTFS zip -> dim_* parquet
uv run python -m analytics.route_shapes     # official route paths + observed fit
uv run python -m analytics.route_stops      # real stops placed on those paths (crossings need these)
uv run python -m ingest.to_parquet          # raw -> bronze
uv run python -m analytics.silver           # bronze (+ recordings) -> silver
uv run python -m analytics.route_geometry   # route paths from GPS
uv run python -m analytics.crossings        # linear referencing
scripts\run_dbt.ps1 build                   # headways, wait time, report card
uv run python -m analytics.profile_rt --out docs\data_profile_rt.md
uv run python -m analytics.profile_trips --out docs\data_profile_trips.md
uv run python -m analytics.validate_interpolation --max-routes 980 --out docs\validation.md
uv run python -m analytics.repeatability --out docs\repeatability.md  # does it repeat?
uv run streamlit run app\streamlit_app.py
uv run python -m analytics.weekly_report --out docs\weekly_report.md
docker compose up -d                           # Redpanda, Console :8080, Postgres :5433
docker compose --profile observability up -d   # Prometheus :9090, Grafana :3000, no login
docker compose --profile airflow up -d         # Airflow :8081
```

Two environments, on purpose (see [adr/006](adr/006-separate-environments.md)): `.venv` for
everything, `.venv-dbt` for dbt. Spark runs only in its container:
`docker compose --profile spark run --rm spark`.

Data on disk (all gitignored, D drive): `data/raw`, `data/bronze`, `data/silver`,
`data/marts`, `data/warehouse.duckdb`, and `data/recordings` (a worktree of the `recordings` branch).

## Next, in order

Everything left either needs the user or needs time.

1. **Rewrite `docs/data_profile.md`** against the new marts — the last document still carrying a
   staleness banner. `docs/findings.md` is the model to follow. Its section on `route_id` pairing
   is the part that most needs replacing: that inference is what `route_identity.md` disproves.
2. **Keep recording.** This is the binding constraint on every number in the repo. 18 hours so far:
   one evening peak and two partial nights. Nothing has been seen twice in the same time band, so
   no finding can yet be called typical. `docs/CLOUD_RECORDING.md` is the cheap way to get a week.
3. **Load test** (`ingest/replay.py --speed 50`) and **chaos tests** (restart Redpanda mid-stream,
   kill the Spark job, stop Postgres under the live sink). **Ask the user first** — these are the
   heavy runs, and the laptop has no GPU and 16 GB.
4. ~~Switch crossings over to real stops.~~ **Done 2026-12-17 night.** What is left at stop level:
   a single stop in a single time band carries a median of only 8 headways (60 at most), so
   stop-level figures are indicative where route-level ones are solid. More recording is the only
   fix. The old plan, kept for the record:
   - `analytics/route_stops.py` places all 6,862 stops on the official paths — 65,245 placements,
     99.5% of routes with stop order agreeing with the geometry, median 5 m off the line.
     Exposed as `stg_route_stops`.
   - `crossings_at()` and `ambiguous_among()` in `analytics/crossings.py` take reference distances
     as data rather than computing them from a spacing, so stops drop straight in. Both are
     covered by tests, including that a stop sitting exactly on a fix is counted once.

   What is left is the wiring: have `build()` take each route's stops from `route_stops.parquet`
   (falling back to the 500 m spacing for the 10 routes whose stop order disagrees), add
   `stop_id`/`stop_name` to the crossings schema, and carry them through the marts and the app.
   Expect the aggregate numbers to barely move — real stops sit a median 492 m apart against the
   stand-in's 500 m (findings.md section 7) — so this buys named stops, not different answers.
   A full crossings rebuild is about 8 minutes on 29 hours of feed.
5. **Do not** add on-time performance or excess wait time on a nearest-start-time match. Only 6.6%
   of observed trips start when the schedule says; the nearest scheduled start is a median 5 min
   away. The last section of [route_identity.md](route_identity.md) has the numbers.


### Done since the last note

- Prometheus metrics from the recorder and poller (`--metrics-port`, 9108/9109), Prometheus and
  Grafana behind the `observability` compose profile, one provisioned dashboard and four alert
  rules. Prometheus scrapes Redpanda at `/public_metrics`, not `/metrics`.
- Reference points where a route path passes close to itself are flagged `ambiguous` and excluded
  from headways. They are 6.5% of points and carry 68% of the interpolation error tail; dropping
  them takes mean error from 9.4 s to 5.9 s.
- The whole chain was rebuilt and every published number refreshed over 18 hours of feed.
- Four Airflow DAGs in `orchestration/` (not `airflow/`: that name shadows the installed package),
  behind the `airflow` compose profile. CI parses them for real by building the image.
- The Postgres live-state sink and the app's live map, with standing buses hidden by default —
  without that filter a depot reads as bunching, 66.6% against 7.4%.
- `analytics/weekly_report.py` and `docs/weekly_report.md`.
- The static GTFS feed, loaded and wired through: real route identity, official shapes, and the
  first validation against something other than this project's own output.
- The app's route map now greys the stretches dropped from headways, and the wait chart breaks
  at unmeasured points instead of joining across them.

## Waiting on the user

- ~~Static GTFS zip~~ **arrived 2026-12-17**, at `data/static/delhi_buses_static_gtfs_v1.zip`,
  unpacked to `data/static/gtfs/`. Both are gitignored; keep the zip, it is the only copy.
- **Ground truth:** an hour at a busy stop writing down route numbers and arrival times, twice. It is
  the one check that would catch an error the method and the feed share, and it is the thing a
  reader remembers. [validation.md](validation.md) checks the method against itself, which is not
  the same.
- **Laptop sleep off** while the recorder runs.

## House rules for this repo

- The user talks Hinglish; reply in Hinglish.
- Push at every milestone. Commit identity is set in the repo config.
- `.env` holds the API key and is gitignored. Never print or commit it. **The repo is public.**
- Keep the laptop light: no GPU, 16 GB RAM. Cap containers, `local[2]` for Spark, and ask before a
  load test or any run longer than a few minutes.
- Everything on **D:**. `UV_CACHE_DIR=D:/Harsh Tripathi/.uv-cache` when adding dependencies.
- Say plainly what is not done. The README and the docs list the gaps on purpose; keep it that way.
