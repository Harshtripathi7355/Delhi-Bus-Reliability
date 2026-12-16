# Resume here

Working notes for whoever picks this up next. Updated 2026-12-17, ~05:00 IST.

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

Phases 0–3 are done, verified and pushed, plus the Streamlit app, CI, ADRs, the write-ups and
the observability stack.
The headline result is in [findings.md](findings.md); read [data_profile.md](data_profile.md)
before designing anything downstream.

Verified end to end: Redpanda ingestion, the Spark streaming job (dedupe, state, DLQ, and a rerun
against the same checkpoint adding nothing), 986 derived route paths, 588,431 crossings, 24 dbt
nodes green, the app rendering under `AppTest`, and Prometheus scraping the recorder with the
Grafana dashboard provisioned from disk. 43 tests, CI green.

All published numbers now cover 18 hours of feed over two stretches (2026-12-14 afternoon to
night, and 2026-12-17 overnight). `findings.md`, `data_profile.md`, the README and the app's
method tab were updated together and agree.

### Rebuild everything

```powershell
uv run python -m ingest.to_parquet          # raw -> bronze
uv run python -m analytics.silver           # bronze (+ recordings) -> silver
uv run python -m analytics.route_geometry   # route paths from GPS
uv run python -m analytics.crossings        # linear referencing
scripts\run_dbt.ps1 build                   # headways, wait time, report card
uv run python -m analytics.profile_rt --out docs\data_profile_rt.md
uv run python -m analytics.profile_trips --out docs\data_profile_trips.md
uv run python -m analytics.validate_interpolation --max-routes 980 --out docs\validation.md
uv run streamlit run app\streamlit_app.py
docker compose --profile observability up -d   # Prometheus :9090, Grafana :3000, no login
```

Two environments, on purpose (see [adr/006](adr/006-separate-environments.md)): `.venv` for
everything, `.venv-dbt` for dbt. Spark runs only in its container:
`docker compose --profile spark run --rm spark`.

Data on disk (all gitignored, D drive): `data/raw`, `data/bronze`, `data/silver`,
`data/marts`, `data/warehouse.duckdb`, and `data/recordings` (a worktree of the `recordings` branch).

## Next, in order

1. **Phase 4: Airflow DAGs** — static refresh, hourly compaction, the daily analytics chain. Nothing
   orchestrates the rebuild today; it is run by hand. Airflow is heavy for this laptop, so put it
   behind a compose profile like the observability stack and keep it off by default.
2. **Postgres live state and a live map** in the app. Plan's Phase 5 item 1; the only part of the
   app spec not built.
3. **Keep recording.** The numbers still rest on 18 hours, with one evening peak and two partial
   nights. No figure has been seen twice in the same time band. A week would make the findings
   defensible; `docs/CLOUD_RECORDING.md` is the cheap way to get it.
4. **Load test** (`ingest/replay.py --speed 50`) and chaos tests. **Ask the user first** — these are
   the heavy runs.
5. **Static GTFS**, whenever it arrives: load the `dim_*` tables, then add EWT, on-time performance
   and ghost trips, and compare the derived stops with the real ones.

### Done since the last note

- Prometheus metrics from the recorder and poller (`--metrics-port`, 9108/9109), Prometheus and
  Grafana behind the `observability` compose profile, one provisioned dashboard and four alert
  rules. Prometheus scrapes Redpanda at `/public_metrics`, not `/metrics`.
- Reference points where a route path passes close to itself are flagged `ambiguous` and excluded
  from headways. They are 6.5% of points and carry 68% of the interpolation error tail; dropping
  them takes mean error from 9.4 s to 5.9 s.
- The whole chain was rebuilt and every published number refreshed.

## Waiting on the user

- **Static GTFS zip** from the Delhi Transport Stack data catalogue, into `data\static\`. The API key
  does not serve it, the portal needs a browser, and the public archives are dead.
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
