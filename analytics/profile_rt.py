"""Profile the recorded GTFS-RT data (bronze Parquet) with DuckDB and print a Markdown report.

    python -m ingest.to_parquet && python -m analytics.profile_rt --out docs/data_profile_rt.md

DuckDB scans Parquet from disk, so this stays light even on days of data.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb

from analytics.silver import NCR

# Generous Delhi NCR box: anything outside is a bad fix, not a bus.
# The same box the cleaning rules use, imported rather than restated: this file profiles how many
# fixes fall outside it, and the two drifting apart would make the profile describe a geofence the
# pipeline does not apply. They had drifted -- this copy still read 29.5 after silver moved to 30.0.
NCR_BBOX = NCR


def q(con, sql: str):
    return con.execute(sql).fetchall()


def table(con, sql: str) -> str:
    rel = con.execute(sql)
    cols = [d[0] for d in rel.description]
    rows = rel.fetchall()
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        out.append("| " + " | ".join(_fmt(v) for v in r) + " |")
    return "\n".join(out)


def _fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:,.2f}"
    if isinstance(v, int):
        return f"{v:,}"
    return "" if v is None else str(v)


def build_report(glob: str) -> str:
    con = duckdb.connect()
    con.execute(f"CREATE VIEW b AS SELECT * FROM read_parquet('{glob}', hive_partitioning=true)")
    b = NCR_BBOX
    parts: list[str] = ["# GTFS-RT data profile (auto-generated)\n"]

    parts.append("## Coverage\n")
    parts.append(table(con, """
        SELECT count(DISTINCT feed_ts) AS snapshots,
               count(*) AS position_rows,
               to_timestamp(min(feed_ts)) AT TIME ZONE 'Asia/Kolkata' AS first_ist,
               to_timestamp(max(feed_ts)) AT TIME ZONE 'Asia/Kolkata' AS last_ist,
               round((max(feed_ts) - min(feed_ts)) / 3600.0, 2) AS hours_spanned,
               count(DISTINCT vehicle_id) AS vehicles, count(DISTINCT route_id) AS routes,
               count(DISTINCT trip_id) AS trips
        FROM b"""))

    parts.append("\n## Feed refresh interval (s between consecutive snapshots)\n")
    parts.append(table(con, """
        WITH s AS (SELECT DISTINCT feed_ts FROM b),
        d AS (SELECT feed_ts - lag(feed_ts) OVER (ORDER BY feed_ts) AS gap FROM s)
        SELECT min(gap) AS min, quantile_cont(gap, 0.5) AS p50, quantile_cont(gap, 0.9) AS p90,
               max(gap) AS max, count(*) FILTER (WHERE gap > 120) AS gaps_over_2min
        FROM d WHERE gap IS NOT NULL"""))

    parts.append("\n## Vehicles per snapshot, by IST hour\n")
    parts.append(table(con, """
        WITH s AS (SELECT feed_ts, count(*) AS n FROM b GROUP BY feed_ts)
        SELECT hour(to_timestamp(feed_ts) AT TIME ZONE 'Asia/Kolkata') AS ist_hour,
               count(*) AS snapshots, min(n) AS min_vehicles, round(avg(n)) AS avg_vehicles,
               max(n) AS max_vehicles
        FROM s GROUP BY 1 ORDER BY 1"""))

    parts.append("\n## Field presence (% of rows)\n")
    parts.append(table(con, """
        SELECT round(100 * avg((trip_id IS NOT NULL)::int), 2) AS trip_id,
               round(100 * avg((route_id IS NOT NULL)::int), 2) AS route_id,
               round(100 * avg((start_time IS NOT NULL)::int), 2) AS start_time,
               round(100 * avg((speed_mps IS NOT NULL)::int), 2) AS speed,
               round(100 * avg((bearing IS NOT NULL)::int), 2) AS bearing,
               round(100 * avg((vehicle_ts IS NOT NULL)::int), 2) AS vehicle_ts,
               round(100 * avg((label IS NOT NULL)::int), 2) AS label
        FROM b"""))

    parts.append("\n## Data quality (cleaning-rule inputs)\n")
    parts.append(table(con, f"""
        WITH snapdup AS (
            SELECT sum(c - 1) AS dup FROM (SELECT count(*) c FROM b GROUP BY feed_ts, vehicle_id)
        ),
        repeat AS (  -- same vehicle position re-sent in a later snapshot (no new GPS fix)
            SELECT count(*) - count(DISTINCT (vehicle_id, vehicle_ts)) AS rep FROM b
        )
        SELECT count(*) AS rows,
               round(100 * avg((lat = 0 OR lon = 0 OR lat IS NULL)::int), 3) AS pct_zero_or_null,
               round(100 * avg((NOT (lat BETWEEN {b['lat_min']} AND {b['lat_max']}
                                     AND lon BETWEEN {b['lon_min']} AND {b['lon_max']}))::int), 3)
                   AS pct_outside_ncr,
               (SELECT dup FROM snapdup) AS dup_vehicle_in_same_snapshot,
               round(100.0 * (SELECT rep FROM repeat) / count(*), 2) AS pct_repeated_fix,
               round(100 * avg((feed_ts - vehicle_ts > 300)::int), 2) AS pct_stale_over_5min,
               round(100 * avg((vehicle_ts > feed_ts)::int), 3) AS pct_vehicle_ts_in_future
        FROM b"""))

    parts.append("\n## Latency: feed_ts − vehicle_ts (s), distinct fixes only\n")
    parts.append(table(con, """
        WITH f AS (SELECT vehicle_id, vehicle_ts, min(feed_ts) AS first_feed_ts
                   FROM b WHERE vehicle_ts IS NOT NULL GROUP BY 1, 2)
        SELECT quantile_cont(first_feed_ts - vehicle_ts, 0.5) AS p50,
               quantile_cont(first_feed_ts - vehicle_ts, 0.9) AS p90,
               quantile_cont(first_feed_ts - vehicle_ts, 0.99) AS p99,
               max(first_feed_ts - vehicle_ts) AS max
        FROM f"""))

    parts.append("\n## Per-vehicle reporting interval (s between distinct GPS fixes)\n")
    parts.append(table(con, """
        WITH f AS (SELECT DISTINCT vehicle_id, vehicle_ts FROM b WHERE vehicle_ts IS NOT NULL),
        d AS (SELECT vehicle_ts - lag(vehicle_ts) OVER (PARTITION BY vehicle_id ORDER BY vehicle_ts)
                     AS gap FROM f)
        SELECT quantile_cont(gap, 0.1) AS p10, quantile_cont(gap, 0.5) AS p50,
               quantile_cont(gap, 0.9) AS p90, quantile_cont(gap, 0.99) AS p99,
               round(100 * avg((gap > 300)::int), 2) AS pct_gaps_over_5min
        FROM d WHERE gap IS NOT NULL"""))

    parts.append("\n## Speed (m/s per the GTFS-RT spec)\n")
    parts.append(table(con, """
        SELECT round(100 * avg((speed_mps = 0)::int), 1) AS pct_zero,
               quantile_cont(speed_mps, 0.5) AS p50, quantile_cont(speed_mps, 0.9) AS p90,
               quantile_cont(speed_mps, 0.99) AS p99, max(speed_mps) AS max,
               count(*) FILTER (WHERE speed_mps > 27.8) AS rows_over_100kmph
        FROM b"""))

    parts.append("\n## Trip descriptors\n")
    parts.append(table(con, """
        SELECT schedule_relationship, count(*) AS rows,
               round(100 * avg(
                   regexp_matches(trip_id, '^' || route_id || '_\\d+_\\d+_\\d+$')::int), 2)
                   AS pct_tripid_is_route_hh_mm_n,
               round(100 * avg((split_part(trip_id, '_', 2) || ':' || split_part(trip_id, '_', 3)
                                 = substr(start_time, 1, 2)::int::varchar || ':'
                                   || substr(start_time, 4, 2)::int::varchar)::int), 2)
                   AS pct_tripid_hhmm_eq_start_time
        FROM b GROUP BY 1 ORDER BY 2 DESC"""))

    parts.append("\n## Vehicle registration prefixes (top 10)\n")
    parts.append(table(con, """
        SELECT substr(vehicle_id, 1, 6) AS prefix, count(DISTINCT vehicle_id) AS vehicles
        FROM b GROUP BY 1 ORDER BY 2 DESC LIMIT 10"""))

    parts.append("\n## Busiest routes (distinct vehicles seen)\n")
    parts.append(table(con, """
        SELECT route_id, count(DISTINCT vehicle_id) AS vehicles, count(DISTINCT trip_id) AS trips
        FROM b GROUP BY 1 ORDER BY 2 DESC LIMIT 10"""))
    return "\n".join(parts) + "\n"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--glob", default="data/bronze/date=*/hour=*/*.parquet")
    ap.add_argument("--out", default=None, help="write the Markdown here (UTF-8) instead of stdout")
    args = ap.parse_args(argv)
    report = build_report(args.glob)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(report, encoding="utf-8")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(report)


if __name__ == "__main__":
    main()
