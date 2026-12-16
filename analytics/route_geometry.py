"""Build each route's path from observed trajectories, since the feed has no shapes.txt.

The feed carries no static GTFS (see docs/data_profile.md), so the route polyline that linear
referencing needs is derived from the buses themselves:

1. group fixes by physical route and direction -- `route_id` is a direction and ids pair as
   (odd, odd+1), so route_pair = (route_id + 1) / 2 and direction = route_id % 2;
2. keep trips that are long enough and densely enough observed to show the whole path;
3. take the **median-length** qualifying trip as the reference trajectory, which resists both
   truncated trips and wandering outliers, and simplify it;
4. score the fit: the median distance from other trips' fixes to that line. A route whose trips
   disagree gets a low score and is excluded from reliability reporting rather than guessed at.

Everything is computed in metres (UTM 43N / EPSG:32643), so distances are real distances.

    python -m analytics.route_geometry --out data/marts/route_geometry.parquet
"""

from __future__ import annotations

import argparse
import logging
from dataclasses import asdict, dataclass
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from pyproj import Transformer
from shapely.geometry import LineString, Point

log = logging.getLogger("route_geometry")

TO_M = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True)
TO_WGS = Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True)

MIN_FIXES_PER_TRIP = 25  # ~12 min of reporting at one fix every 30 s
MIN_TRIP_SPAN_S = 600
MAX_TRIP_SPAN_S = 4 * 3600  # some trip ids are never closed; cap them
MIN_TRIPS_PER_ROUTE = 5
SIMPLIFY_M = 25.0
GOOD_FIT_M = 150.0  # median fix-to-line distance at or below this: usable geometry
FIT_SAMPLE_TRIPS = 15
MIN_PATH_M = 2000.0  # a "trip" shorter than this never left the neighbourhood


@dataclass
class RouteGeometry:
    route_pair: int
    direction: int
    route_ids: str
    n_trips: int
    n_fixes_reference: int
    length_m: float
    median_fit_m: float
    p90_fit_m: float
    pct_within_150m: float
    confidence: str
    wkt_wgs84: str


def _load_trips(con: duckdb.DuckDBPyConnection, silver_glob: str) -> None:
    con.execute(f"""
        CREATE OR REPLACE TABLE fixes AS
        SELECT CAST((CAST(route_id AS INT) + 1) / 2 AS INT) AS route_pair,
               CAST(route_id AS INT) % 2 AS direction,
               route_id, trip_id, vehicle_id, vehicle_ts, lat, lon
        FROM read_parquet('{silver_glob}', hive_partitioning=true)
        WHERE reject_reason IS NULL AND try_cast(route_id AS INT) IS NOT NULL
        ORDER BY route_pair, direction, trip_id, vehicle_ts
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE good_trips AS
        SELECT route_pair, direction, trip_id, count(*) AS n_fixes,
               max(vehicle_ts) - min(vehicle_ts) AS span_s
        FROM fixes
        GROUP BY 1, 2, 3
        HAVING count(*) >= {MIN_FIXES_PER_TRIP}
           AND max(vehicle_ts) - min(vehicle_ts) BETWEEN {MIN_TRIP_SPAN_S} AND {MAX_TRIP_SPAN_S}
    """)


def _trip_line(rows: list[tuple[float, float]]) -> LineString | None:
    """Metric LineString through a trip's fixes, with consecutive duplicates removed."""
    pts: list[tuple[float, float]] = []
    for lon, lat in rows:
        x, y = TO_M.transform(lon, lat)
        if not pts or (abs(x - pts[-1][0]) > 1 or abs(y - pts[-1][1]) > 1):
            pts.append((x, y))
    return LineString(pts) if len(pts) >= 2 else None


def build_route(
    con: duckdb.DuckDBPyConnection, route_pair: int, direction: int
) -> RouteGeometry | None:
    # One query per route: fetching each trip separately is what made this slow.
    rows = con.execute(
        """
        SELECT f.trip_id, f.lon, f.lat
        FROM fixes f JOIN good_trips g USING (trip_id)
        WHERE f.route_pair = ? AND f.direction = ?
        ORDER BY f.trip_id, f.vehicle_ts
        """,
        [route_pair, direction],
    ).fetchall()
    by_trip: dict[str, list[tuple[float, float]]] = {}
    for trip_id, lon, lat in rows:
        by_trip.setdefault(trip_id, []).append((lon, lat))
    if len(by_trip) < MIN_TRIPS_PER_ROUTE:
        return None

    lines: list[tuple[float, str, LineString]] = []
    for trip_id, pts in by_trip.items():
        line = _trip_line(pts)
        if line is not None and line.length > MIN_PATH_M:
            lines.append((line.length, trip_id, line))
    if len(lines) < MIN_TRIPS_PER_ROUTE:
        return None

    # Reference = a long trip, but not the longest: the extreme is usually a trip id that was
    # never closed and wandered off to a depot. The p80 covers the route without the tail.
    lines.sort(key=lambda t: t[0])
    ref_len, ref_trip, ref_line = lines[min(int(len(lines) * 0.8), len(lines) - 1)]
    ref = ref_line.simplify(SIMPLIFY_M)

    # Fit is measured only over fixes that fall within the reference's extent: a trip running
    # past either end is not a bad fit, it is just longer, and measuring to the endpoint would
    # report kilometres of error for a route that is actually consistent.
    others = [t for t in lines if t[1] != ref_trip]
    others = others[-FIT_SAMPLE_TRIPS:] if len(others) > FIT_SAMPLE_TRIPS else others
    dists: list[float] = []
    for _, _trip_id, line in others:
        for c in line.coords:
            p = Point(c)
            d_along = ref.project(p)
            if 0 < d_along < ref.length:  # inside the reference extent
                dists.append(ref.distance(p))
    if len(dists) < 20:
        return None
    dists.sort()
    median_fit = dists[len(dists) // 2]
    p90_fit = dists[int(len(dists) * 0.9)]
    within = 100.0 * sum(1 for d in dists if d <= GOOD_FIT_M) / len(dists)

    route_ids = str(2 * route_pair - 1 if direction else 2 * route_pair)
    wgs = LineString([TO_WGS.transform(x, y) for x, y in ref.coords])
    return RouteGeometry(
        route_pair=route_pair,
        direction=direction,
        route_ids=route_ids,
        n_trips=len(lines),
        n_fixes_reference=len(by_trip[ref_trip]),
        length_m=round(ref_len, 1),
        median_fit_m=round(median_fit, 1),
        p90_fit_m=round(p90_fit, 1),
        pct_within_150m=round(within, 1),
        confidence="good" if median_fit <= GOOD_FIT_M and within >= 80 else "low",
        wkt_wgs84=wgs.wkt,
    )


SCHEMA = pa.schema(
    [
        ("route_pair", pa.int32()),
        ("direction", pa.int8()),
        ("route_ids", pa.string()),
        ("n_trips", pa.int32()),
        ("n_fixes_reference", pa.int32()),
        ("length_m", pa.float64()),
        ("median_fit_m", pa.float64()),
        ("p90_fit_m", pa.float64()),
        ("pct_within_150m", pa.float64()),
        ("confidence", pa.string()),
        ("wkt_wgs84", pa.string()),
    ]
)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--silver", default="data/silver/**/*.parquet")
    ap.add_argument("--out", default="data/marts/route_geometry.parquet")
    ap.add_argument("--limit", type=int, default=None, help="only the N busiest routes (for tests)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    con = duckdb.connect()
    con.execute("PRAGMA threads=2")
    _load_trips(con, args.silver)
    todo = con.execute(f"""
        SELECT route_pair, direction, count(*) AS trips FROM good_trips
        GROUP BY 1, 2 HAVING count(*) >= {MIN_TRIPS_PER_ROUTE} ORDER BY trips DESC
        {f"LIMIT {args.limit}" if args.limit else ""}
    """).fetchall()
    log.info("%d route/direction pairs to build", len(todo))

    out: list[dict] = []
    for i, (route_pair, direction, _) in enumerate(todo, 1):
        geom = build_route(con, route_pair, direction)
        if geom is not None:
            out.append(asdict(geom))
        if i % 100 == 0:
            log.info("  %d/%d built (%d usable)", i, len(todo), len(out))

    table = pa.Table.from_pylist(out, schema=SCHEMA)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, args.out, compression="zstd")
    good = sum(1 for r in out if r["confidence"] == "good")
    log.info("wrote %s: %d routes (%d good, %d low)", args.out, len(out), good, len(out) - good)


if __name__ == "__main__":
    main()
