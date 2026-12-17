"""Profile what trips and routes mean in this feed, from the silver layer.

Answers the questions that decide the Phase 3 design: is there a schedule hiding in the feed,
does one trip belong to one vehicle, and does `route_id` identify a direction of a route?
(The last question is now answered by the static feed, not by this profile -- see
docs/route_identity.md. The section is kept because its evidence was sound and its
conclusion was not.)

    python -m analytics.profile_trips --out docs/data_profile_trips.md
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb

SILVER = "data/silver/**/*.parquet"


def md_table(con: duckdb.DuckDBPyConnection, sql: str) -> str:
    rel = con.execute(sql)
    cols = [d[0] for d in rel.description]
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for row in rel.fetchall():
        cells = []
        for v in row:
            if v is None:
                cells.append("")
            elif isinstance(v, float):
                cells.append(f"{v:,.3f}")
            elif isinstance(v, int):
                cells.append(f"{v:,}")
            else:
                cells.append(str(v))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def build_report(silver_glob: str = SILVER) -> str:
    con = duckdb.connect()
    con.execute("PRAGMA threads=2")
    con.execute(
        f"CREATE VIEW s AS SELECT * FROM read_parquet('{silver_glob}', hive_partitioning=true) "
        "WHERE reject_reason IS NULL"
    )
    p: list[str] = ["# Trips and routes in the Delhi GTFS-RT feed (auto-generated)\n"]

    p.append("## Trip lifecycle\n")
    p.append(md_table(con, """
        WITH t AS (
            SELECT trip_id, min(vehicle_ts) f, max(vehicle_ts) l,
                   count(*) n, count(DISTINCT vehicle_id) nv
            FROM s GROUP BY 1)
        SELECT count(*) AS trips, round(avg(nv), 3) AS avg_vehicles_per_trip,
               max(nv) AS max_vehicles_per_trip,
               round(quantile_cont((l - f) / 60.0, 0.5), 1) AS p50_span_min,
               round(quantile_cont((l - f) / 60.0, 0.9), 1) AS p90_span_min,
               round(max((l - f) / 60.0), 1) AS max_span_min,
               round(quantile_cont(n, 0.5), 0) AS p50_fixes
        FROM t"""))

    p.append("\n## Is `start_time` a planned time?\n")
    p.append("`first_seen - start_time`, in seconds. A planned time would sit well before the "
             "first sighting; a value near zero means the trip was created as the bus began.\n")
    p.append(md_table(con, """
        WITH t AS (SELECT trip_id, any_value(start_time) st, any_value(start_date) sd,
                          min(vehicle_ts) f FROM s GROUP BY 1),
        d AS (SELECT f - epoch(strptime(sd || ' ' || st, '%Y%m%d %H:%M:%S')
                               AT TIME ZONE 'Asia/Kolkata') AS delta FROM t)
        SELECT round(quantile_cont(delta, 0.05), 0) AS p5,
               round(quantile_cont(delta, 0.25), 0) AS p25,
               round(quantile_cont(delta, 0.5), 0) AS p50,
               round(quantile_cont(delta, 0.75), 0) AS p75,
               round(quantile_cont(delta, 0.95), 0) AS p95,
               round(100 * avg((abs(delta) <= 60)::int), 1) AS pct_within_1min
        FROM d"""))

    p.append("\n## Vehicles, trips and routes per service day\n")
    p.append(md_table(con, """
        WITH v AS (SELECT vehicle_id, service_date, count(DISTINCT trip_id) nt,
                          count(DISTINCT route_id) nr FROM s GROUP BY 1, 2)
        SELECT service_date, count(*) AS vehicles, round(avg(nt), 1) AS avg_trips,
               max(nt) AS max_trips, round(avg(nr), 2) AS avg_route_ids,
               max(nr) AS max_route_ids
        FROM v GROUP BY 1 ORDER BY 1"""))

    p.append("\n## Do `route_id`s come in sibling pairs?\n")
    p.append("Pairing an odd id with the next even id (`r`, `r+1`).\n")
    p.append(md_table(con, """
        WITH r AS (SELECT DISTINCT CAST(route_id AS INT) rid FROM s
                   WHERE try_cast(route_id AS INT) IS NOT NULL),
        pr AS (SELECT rid, CASE WHEN rid % 2 = 1 THEN rid + 1 ELSE rid - 1 END AS sib FROM r)
        SELECT count(*) AS route_ids,
               count(*) FILTER (WHERE sib IN (SELECT rid FROM r)) AS with_sibling,
               round(100.0 * count(*) FILTER (WHERE sib IN (SELECT rid FROM r))
                     / count(*), 1) AS pct
        FROM pr"""))

    p.append("\n## Are siblings the two directions of one route?\n")
    p.append("**Superseded, and kept because it is instructive.** The static feed names every "
             "route and its direction, so this no longer has to be inferred -- and it showed the "
             "inference below was right about the phenomenon and wrong about which ids pair. See "
             "[route_identity.md](route_identity.md).\n")
    p.append("`net_dlat`/`net_dlon` are the average start-to-end displacement of a trip. Opposite "
             "signs within a pair mean the two ids run the same corridor in opposite directions; "
             "`centre_dist_km` is how far apart the two corridors' midpoints sit.\n")
    p.append(md_table(con, """
        WITH t AS (SELECT route_id, trip_id,
                          arg_min(lat, vehicle_ts) slat, arg_min(lon, vehicle_ts) slon,
                          arg_max(lat, vehicle_ts) elat, arg_max(lon, vehicle_ts) elon
                   FROM s GROUP BY 1, 2 HAVING count(*) >= 30),
        r AS (SELECT CAST(route_id AS INT) rid, count(*) trips,
                     avg(elat - slat) dlat, avg(elon - slon) dlon,
                     avg((slat + elat) / 2) clat, avg((slon + elon) / 2) clon
              FROM t WHERE try_cast(route_id AS INT) IS NOT NULL GROUP BY 1)
        SELECT a.rid AS route_id, b.rid AS sibling, a.trips, b.trips AS sibling_trips,
               round(a.dlat, 4) AS net_dlat, round(b.dlat, 4) AS sib_net_dlat,
               round(a.dlon, 4) AS net_dlon, round(b.dlon, 4) AS sib_net_dlon,
               round(sqrt(pow((a.clat - b.clat) * 111, 2)
                          + pow((a.clon - b.clon) * 98, 2)), 2) AS centre_dist_km
        FROM r a JOIN r b ON b.rid = a.rid + 1 AND a.rid % 2 = 1
        ORDER BY a.trips + b.trips DESC LIMIT 10"""))

    p.append("\n### How often do siblings disagree?\n")
    p.append("Share of sibling pairs whose net displacement is opposite on both axes.\n")
    p.append(md_table(con, """
        WITH t AS (SELECT route_id, trip_id,
                          arg_min(lat, vehicle_ts) slat, arg_min(lon, vehicle_ts) slon,
                          arg_max(lat, vehicle_ts) elat, arg_max(lon, vehicle_ts) elon
                   FROM s GROUP BY 1, 2 HAVING count(*) >= 30),
        r AS (SELECT CAST(route_id AS INT) rid, count(*) trips,
                     avg(elat - slat) dlat, avg(elon - slon) dlon
              FROM t WHERE try_cast(route_id AS INT) IS NOT NULL GROUP BY 1 HAVING count(*) >= 5),
        pairs AS (SELECT a.dlat a1, b.dlat b1, a.dlon a2, b.dlon b2
                  FROM r a JOIN r b ON b.rid = a.rid + 1 AND a.rid % 2 = 1)
        SELECT count(*) AS pairs_compared,
               round(100 * avg((a1 * b1 < 0 AND a2 * b2 < 0)::int), 1) AS pct_both_axes_opposed,
               round(100 * avg((a1 * b1 < 0 OR a2 * b2 < 0)::int), 1) AS pct_either_axis_opposed
        FROM pairs"""))

    p.append("\n## Buses in service by hour (IST)\n")
    p.append(md_table(con, """
        SELECT hour(ts_ist) AS ist_hour, count(DISTINCT service_date) AS days,
               round(count(DISTINCT vehicle_id)
                     / count(DISTINCT service_date)) AS vehicles_seen,
               round(count(DISTINCT route_id) / count(DISTINCT service_date)) AS route_ids_seen,
               round(quantile_cont(speed_mps, 0.5) * 3.6, 1) AS median_speed_kmph
        FROM s GROUP BY 1 ORDER BY 1"""))
    return "\n".join(p) + "\n"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--silver", default=SILVER)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    report = build_report(args.silver)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(report, encoding="utf-8")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(report)


if __name__ == "__main__":
    main()
