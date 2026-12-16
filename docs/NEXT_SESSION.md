# Resume here

Working notes for whoever (or whichever session) picks this up next. Updated 2026-12-17.

## First, 30 seconds of checks

```powershell
cd "D:\Harsh Tripathi\Delhi Bus Reliability"
type data\raw\_heartbeat.json                       # recorder alive? status should be "ok"
powershell -File scripts\start_recorder.ps1         # restart it if it died (it dies on sleep/reboot)
git log --oneline -3; git status --short
docker compose ps                                   # Redpanda, if a streaming step is next
```

The recorder dies whenever the laptop sleeps or reboots. It does not resume itself. Restarting is
always safe: it skips nothing and overwrites nothing.

## Where things stand

Phases 0 and 1 are done and pushed. The feed is recorded, Redpanda ingestion works end to end, and
the data is profiled. See [data_profile.md](data_profile.md) for what the feed actually contains —
read that before designing anything downstream, because three findings there change the plan:

1. **No schedule in the feed.** Everything is `ADDED` and `start_time` is created as the bus starts.
   EWT, OTP and ghost trips need static GTFS; headway, AWT and bunching do not.
2. **`route_id` is a direction**, paired as (odd, odd+1). Group by `(route_id + 1) / 2`.
3. **`speed` is unusable** (correlation −0.60 with real movement). Derive speed from positions.

Data on disk (all gitignored, D drive):

| Path | What |
|---|---|
| `data/raw/` | raw `.pb.gz` snapshots from the laptop recorder |
| `data/bronze/` | one Parquet per UTC hour, from `python -m ingest.to_parquet` |
| `data/recordings/` | git worktree of the `recordings` branch (cloud session output) |
| `data/silver/` | deduped + cleaned fixes, from `python -m analytics.silver` |

Rebuild the derived layers any time:

```powershell
uv run python -m ingest.to_parquet          # raw  -> bronze
uv run python -m analytics.silver           # bronze (+ recordings) -> silver
uv run python -m analytics.profile_trips --out docs\data_profile_trips.md
```

## Next, in order

1. **Stop inference without static GTFS** (`analytics/stops.py`). Buses dwell where they pick up
   passengers, so cluster low-movement fixes per physical route and direction into stop candidates,
   order them along the route, and keep a confidence score. This unblocks headways and is the
   honest fallback given finding 1 above.
2. **Headway and AWT marts.** Once there are stop candidates: arrival per (route pair, direction,
   stop, vehicle), then `LAG` for headways, then AWT = Σh²/(2Σh) by time band. Bunching is
   headway < 0.25 × the route's own median headway for that hour, labelled as observed, not
   schedule-relative.
3. **Spark Structured Streaming** (Phase 2). JDK 17 is at `C:\Program Files\Java\jdk-17`;
   `JAVA_HOME` is not set, so set it for the session before running Spark. Keep it to `local[2]`.
4. **Static GTFS**, when the user provides the zip (see below): load `dim_*` tables, then add EWT,
   OTP and ghost trips, and compare inferred stops with the real ones as a validation.

## Waiting on the user

- **Static GTFS zip** from the Delhi Transport Stack data catalogue, into `data\static\`. The API
  key does not serve it (category guesses return 400) and the portal needs a browser. The public
  archives are dead: dataspace.mobi 404s and Transitland is behind Cloudflare.
- **Laptop sleep** must be off while the recorder runs, or recording stops.

## House rules for this repo

- The user talks Hinglish; reply in Hinglish.
- Push at every milestone. Commit identity is already set in the repo config.
- `.env` holds the API key and is gitignored. Never print or commit it. The repo is public.
- Keep the laptop light: no GPU, 16 GB RAM. Cap containers, use `local[2]` for Spark, and ask
  before a load test or any run longer than a few minutes.
- Everything on **D:**. `UV_CACHE_DIR=D:/Harsh Tripathi/.uv-cache` when adding dependencies.
