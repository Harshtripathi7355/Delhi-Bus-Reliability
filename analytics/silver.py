"""Bronze -> silver: merge every recording source, dedupe, and apply the cleaning rules.

Sources overlap on purpose (the laptop recorder and a cloud session may record the same hour),
so rows are deduped on (vehicle_id, vehicle_ts) keeping the earliest feed_ts that carried the fix.
That first sighting is also what end-to-end latency should be measured against.

Every row is kept, valid or not: `reject_reason` says why a row is unusable, so rejects can be
counted and inspected instead of silently disappearing. Rules follow section 6A of the plan.

    python -m analytics.silver --out data/silver
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

import duckdb

log = logging.getLogger("silver")

# The box a fix has to fall in to be a bus rather than bad GPS. Its bounds are not a guess about
# where Delhi is: they are the extent of the operator's own 6,862 stops (lat 28.192 to 29.691, lon
# 76.601 to 77.431) with roughly 30 km of margin on each side.
#
# lat_max was 29.5 until 2026-12-18, which cut below the operator's northernmost stop. Two real
# routes run to Karnal Old Bus Stand at 29.691 -- MAHARANA PRATAP ISBT to Karnal and back, ids 3905
# and 3906 -- so a third of their fixes were being thrown out as bad GPS while sitting a median
# 12.6 m from their own official shape. The visible cost was that 4 of each route's 13 stops never
# received a crossing and so never appeared in the report card. The dbt accepted_range on stop_lat
# had already been widened to 27.5-30.0 for those same stops; this makes the geofence agree with it.
NCR = {"lat_min": 28.0, "lat_max": 30.0, "lon_min": 76.5, "lon_max": 78.0}
STALE_S = 300  # feed_ts - vehicle_ts above this: the fix is old news
JUMP_KMPH = 120.0  # implied speed between consecutive fixes above this: GPS jump
SERVICE_DAY_CUTOFF_H = 4  # a fix before 04:00 IST belongs to the previous service day

# Order matters: the first rule that matches wins, so the reason is the most basic problem.
CLEANING_SQL = f"""
CASE
  WHEN lat IS NULL OR lon IS NULL OR (lat = 0 AND lon = 0) THEN 'null_or_zero_coord'
  WHEN NOT (lat BETWEEN {NCR["lat_min"]} AND {NCR["lat_max"]}
            AND lon BETWEEN {NCR["lon_min"]} AND {NCR["lon_max"]}) THEN 'outside_ncr'
  WHEN vehicle_ts IS NULL THEN 'no_vehicle_ts'
  WHEN vehicle_ts > feed_ts THEN 'vehicle_ts_in_future'
  WHEN feed_ts - vehicle_ts > {STALE_S} THEN 'stale'
  WHEN trip_id IS NULL OR route_id IS NULL THEN 'no_trip'
  WHEN implied_kmph > {JUMP_KMPH} THEN 'gps_jump'
  ELSE NULL
END
"""


def build_sql(sources: list[str]) -> str:
    files = ", ".join(f"'{s}'" for s in sources)
    return f"""
WITH raw AS (
    SELECT * FROM read_parquet([{files}], union_by_name=true)
),
-- One row per distinct GPS fix: the feed repeats a fix until the bus reports a new one.
dedup AS (
    SELECT vehicle_id, vehicle_ts, min(feed_ts) AS feed_ts,
           count(*) AS times_repeated,
           arg_min(entity_id, feed_ts) AS entity_id, arg_min(label, feed_ts) AS label,
           arg_min(trip_id, feed_ts) AS trip_id, arg_min(route_id, feed_ts) AS route_id,
           arg_min(start_date, feed_ts) AS start_date, arg_min(start_time, feed_ts) AS start_time,
           arg_min(schedule_relationship, feed_ts) AS schedule_relationship,
           arg_min(lat, feed_ts) AS lat, arg_min(lon, feed_ts) AS lon,
           arg_min(speed_mps, feed_ts) AS speed_mps, arg_min(bearing, feed_ts) AS bearing
    FROM raw
    GROUP BY vehicle_id, vehicle_ts
),
-- Per-vehicle movement between consecutive fixes, for the GPS-jump rule.
stepped AS (
    SELECT *,
           lag(lat) OVER w AS prev_lat, lag(lon) OVER w AS prev_lon,
           vehicle_ts - lag(vehicle_ts) OVER w AS step_s
    FROM dedup
    WINDOW w AS (PARTITION BY vehicle_id ORDER BY vehicle_ts)
),
measured AS (
    SELECT *,
           CASE WHEN prev_lat IS NULL OR step_s IS NULL OR step_s <= 0 THEN NULL
                ELSE 2 * 6371000 * asin(sqrt(
                       pow(sin(radians(lat - prev_lat) / 2), 2)
                       + cos(radians(prev_lat)) * cos(radians(lat))
                       * pow(sin(radians(lon - prev_lon) / 2), 2)))
           END AS step_m
    FROM stepped
),
speeded AS (
    SELECT *, CASE WHEN step_m IS NULL THEN NULL ELSE step_m / step_s * 3.6 END AS implied_kmph
    FROM measured
)
SELECT vehicle_id, vehicle_ts, feed_ts, times_repeated, feed_ts - vehicle_ts AS feed_lag_s,
       entity_id, label, trip_id, route_id, start_date, start_time, schedule_relationship,
       lat, lon, speed_mps, bearing, step_s, step_m, implied_kmph,
       -- IST timestamp of the fix, and the service day it belongs to (night trips roll back).
       (to_timestamp(vehicle_ts) AT TIME ZONE 'Asia/Kolkata') AS ts_ist,
       CAST((to_timestamp(vehicle_ts) AT TIME ZONE 'Asia/Kolkata')
            - INTERVAL {SERVICE_DAY_CUTOFF_H} HOUR AS DATE) AS service_date,
       {CLEANING_SQL} AS reject_reason
FROM speeded
ORDER BY vehicle_id, vehicle_ts
"""


def default_sources(root: Path) -> list[str]:
    globs = [
        root / "data/bronze/date=*/hour=*/*.parquet",
        root / "data/recordings/date=*/hour=*/*.parquet",
    ]
    return [g.as_posix() for g in globs if list(g.parent.parent.parent.glob(g.parent.parent.name))]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--source", action="append", default=None, help="parquet glob; repeatable")
    ap.add_argument("--out", default="data/silver")
    ap.add_argument("--db", default=None, help="persist a DuckDB file here instead of memory")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    sources = args.source or default_sources(Path.cwd())
    if not sources:
        raise SystemExit("no bronze parquet found: run `python -m ingest.to_parquet` first")
    log.info("sources: %s", sources)

    con = duckdb.connect(args.db or ":memory:")
    con.execute("PRAGMA threads=2")  # laptop-friendly
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    con.execute(f"CREATE OR REPLACE VIEW silver AS {build_sql(sources)}")
    con.execute(
        f"COPY (SELECT * FROM silver) TO '{out.as_posix()}' "
        "(FORMAT parquet, COMPRESSION zstd, PARTITION_BY (service_date), OVERWRITE_OR_IGNORE 1)"
    )
    stats = con.execute("""
        SELECT count(*) AS fixes, count(DISTINCT vehicle_id) AS vehicles,
               count(DISTINCT route_id) AS routes, count(DISTINCT trip_id) AS trips,
               round(100.0 * count(*) FILTER (WHERE reject_reason IS NOT NULL)
                     / count(*), 3) AS pct_rejected,
               round(avg(times_repeated), 2) AS avg_repeats_per_fix
        FROM silver
    """).fetchone()
    log.info("silver: %s fixes, %s vehicles, %s routes, %s trips, %s%% rejected, %sx repeats",
             *stats)
    for reason, n in con.execute("""
        SELECT coalesce(reject_reason, '(valid)'), count(*) FROM silver GROUP BY 1 ORDER BY 2 DESC
    """).fetchall():
        log.info("  %-22s %d", reason, n)


if __name__ == "__main__":
    main()
