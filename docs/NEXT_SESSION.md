# Resume here

Working notes for whoever picks this up next. Updated 2026-12-17, ~02:00 IST.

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

Phases 0–3 are done, verified and pushed, plus the Streamlit app, CI, ADRs and the write-ups.
The headline result is in [findings.md](findings.md); read [data_profile.md](data_profile.md)
before designing anything downstream.

Verified end to end: Redpanda ingestion, the Spark streaming job (dedupe, state, DLQ, and a rerun
against the same checkpoint adding nothing), 980 derived route paths, 576,818 crossings, 23 dbt
nodes green, and the app rendering under `AppTest`. 37 tests, CI green.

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
```

Two environments, on purpose (see [adr/006](adr/006-separate-environments.md)): `.venv` for
everything, `.venv-dbt` for dbt. Spark runs only in its container:
`docker compose --profile spark run --rm spark`.

Data on disk (all gitignored, D drive): `data/raw`, `data/bronze`, `data/silver`,
`data/marts`, `data/warehouse.duckdb`, and `data/recordings` (a worktree of the `recordings` branch).

## Next, in order

1. **Rerun the numbers over the longer recording.** Everything published rests on one 12-hour
   window (2026-12-14). The recorder has been running since 2026-12-17 00:37 IST, so there is a
   second day to fold in. Rebuild as above, then update the numbers quoted in `findings.md`,
   `data_profile.md` and the README. **Any number in those files that moves must be changed in all
   three.**
2. **Flag self-proximate route points.** The 1.4% error tail in [validation.md](validation.md) is
   where a route path passes close to itself, so projecting a position onto the line is ambiguous.
   Detect those points and lower their confidence, or drop them.
3. **Phase 4: observability.** Prometheus metrics from the poller (last successful poll, events
   produced, feed staleness) and from Spark's `StreamingQueryListener`, plus Prometheus and Grafana
   in compose behind a profile with a provisioned dashboard.
4. **Phase 4: Airflow DAGs** — static refresh, hourly compaction, the daily analytics chain.
5. **Postgres live state and a live map** in the app. Plan's Phase 5 item 1; the only part of the
   app spec not built.
6. **Load test** (`ingest/replay.py --speed 50`) and chaos tests. **Ask the user first** — these are
   the heavy runs.
7. **Static GTFS**, whenever it arrives: load the `dim_*` tables, then add EWT, on-time performance
   and ghost trips, and compare the derived stops with the real ones.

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
