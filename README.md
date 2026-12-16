# dilli-bus-pulse: Delhi Bus Reliability Tracker

This project is a streaming pipeline that reads Delhi's live bus GPS feed (GTFS-Realtime) and turns it into a
**reliability report card for every route**. For each route it measures real wait times (Excess Wait Time),
how often buses bunch together, and how many scheduled trips never appear on GPS.

> Work in progress. **Phase 0 (data access and recording) is done.**

## Status

| Phase | What | State |
|---|---|---|
| 0 | Feed access, raw recorder, profiling | ✅ 18 h recorded (laptop + cloud) |
| 1 | Kafka (Redpanda) ingestion + replay | ✅ verified end to end |
| 2 | Spark Structured Streaming (clean, dedupe, enrich, live state) | ⏳ |
| 3 | Arrival inference (linear referencing) + dbt reliability marts | ⏳ |
| 4 | Airflow + Prometheus/Grafana observability | ⏳ |
| 5 | Streamlit live map + route report cards | ⏳ |
| 6 | Load and chaos tests, CI, deploy | ⏳ |

## Data source

The data comes from the **Delhi Transport Stack**, the open transit data platform of the Transport Dept, GNCTD
(`delhi.transportstack.in`). The dataset is *Delhi Buses: GTFS-RT feed (DTC / DoT)*.

- Endpoint: `https://dts-backend.transportstack.in/api/dataset/otd/get-file?agency=delhi-buses&category=realtime_gtfs&filename=VehiclePositions.pb`
- Auth: an **`x-api-key` header**. The key is free after registering on the portal. Older OTD docs used `?key=`, which no longer works.
- On 2026-12-14 the feed refreshed about every 25 s and carried about 3,600 vehicles on about 1,330 routes. Each snapshot is about 395 KB of protobuf, or about 130 KB gzipped.

## Quick start (Windows, uv)

```powershell
uv sync
copy .env.example .env        # then put your DTS_API_KEY in .env
uv run python -m ingest.recorder --max-polls 3     # quick check
powershell -File scripts\start_recorder.ps1        # record in the background
powershell -File scripts\stop_recorder.ps1
uv run pytest
```

The recorder writes `data/raw/date=YYYY-MM-DD/hour=HH/feed_<feed_ts>.pb.gz`. The date and hour are in UTC and come from
the feed header timestamp. A snapshot whose header timestamp has not changed since the last poll is skipped.
`data/raw/_heartbeat.json` holds the time of the last successful poll and the running counts.

### Recording in the cloud

[docs/CLOUD_RECORDING.md](docs/CLOUD_RECORDING.md) is a runbook for recording from a Claude Code cloud session (or any Linux
box) with `scripts/cloud_record.sh`. It pushes one bronze Parquet file per UTC hour to the
[`recordings`](https://github.com/Harshtripathi7355/Delhi-Bus-Reliability/tree/recordings) branch, about 115 MB a day.

## Running the stack

```powershell
docker compose up -d          # Redpanda + Console (http://localhost:8080) + topic setup
uv run python -m ingest.poller                              # live feed -> Kafka
uv run python -m ingest.replay --date 2026-12-14 --hours 20 --speed 10   # replay -> Kafka
docker compose down           # keeps the volume; add -v to wipe it
```

Verified on 2026-12-17: a replay of 10 snapshots produced 5,652 records at about 6,200 rec/s with
nothing failed, spread over all 6 partitions and keyed by `vehicle_id`. Redpanda held at about
240 MB of its 1 GB cap.

## Volume estimate

About 3,600 vehicles at one update every 25–30 s gives roughly **10–12M position events a day**. Gzipped raw
snapshots take about 380 MB a day.
