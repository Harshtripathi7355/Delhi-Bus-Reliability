# Resume here

Working notes for whoever picks this up next. Updated 2026-12-17, ~07:40 IST.

## READ THIS FIRST: the published numbers are stale

The static GTFS feed arrived this morning and the route identity changed under everything
(**[route_identity.md](route_identity.md)** — read it before anything else). The pipeline, the
marts, the app and the tests are all migrated and green. `docs/findings.md`, `README.md` and the
app's method tab have been rewritten against the new marts; **`docs/data_profile.md` still quotes
the old numbers**, computed when unrelated
routes were being averaged together. Do not quote them. The new figures, from this morning's
rebuild, are:

| | old (derived identity) | new (static identity) |
|---|---|---|
| route directions scored | 675 | **903** |
| distinct bus numbers | not knowable | **559** scored, 1,257 observed |
| headways | 480,038 | **466,387** |
| crossings | 588,431 | **676,190** |
| routes with a usable path | 986 derived | **1,749** official |
| median fix-to-path distance | 11.7 m (self-check) | **10 m (against the official shape)** |
| reference points flagged ambiguous | 6.54% | **2.03%** |
| off-route fixes dropped | 11.97% | 10.33% |
| dbt nodes | 24 | **46** |

Rewriting those four documents against the new marts is the first job of the next session.

## First, 30 seconds of checks

```powershell
cd "D:\Harsh Tripathi\Delhi Bus Reliability"
type data\raw\_heartbeat.json                       # recorder alive? status should be "ok"
powershell -File scripts\start_recorder.ps1         # restart it if it died (it dies on sleep/reboot)
git log --oneline -3; git status --short
```

The recorder dies whenever the laptop sleeps or reboots and does not resume itself. Restarting is
always safe: it skips nothing and overwrites nothing.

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
4. **Real stops instead of 500 m reference points.** The feed ships 6,862 stops and 2.7M
   stop_times, loaded as `stg_stops` but not yet used. Projecting stops onto the official path
   instead of arbitrary points is a change of input, not of method (`analytics/crossings.py`),
   and it turns "the wait at km 7.5" into "the wait at Azadpur Terminal".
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
