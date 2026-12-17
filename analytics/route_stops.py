"""Where each route's real stops sit along its official path.

Until the static feed arrived there were no stops, so the route was cut into reference points
every 500 m and those stood in for them. They were always a stand-in: a point may sit between
two real stops, or in the middle of a flyover where no one waits. The feed ships 6,862 stops and
2.7M stop_times, so the stand-in can go.

The output is one row per (route, stop): the stop's distance along the route's official path, in
the same metres `crossings.py` measures `ref_point_m` in. Downstream nothing else changes --
`crossings_at` takes reference distances as data, so real stops drop straight in.

Two checks the stand-in never needed:

- **How far the stop is from the path.** A stop that projects 400 m away is not on this route;
  it usually means the trip's shape and its stop list disagree. Those are dropped.
- **Whether the stop sequence agrees with the geometry.** The schedule's `stop_sequence` says
  what order the bus visits them in. If projecting them onto the line puts them in a different
  order, the shape and the stop list are not describing the same journey, and a headway measured
  at those stops would be between the wrong pair of buses. `monotonic_pct` records the agreement
  per route so a disagreeing route can be excluded rather than quietly used.

    python -m analytics.route_stops --out data/marts/route_stops.parquet
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import shapely
from pyproj import Transformer
from shapely import LineString

log = logging.getLogger("route_stops")

TO_M = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True)

STATIC_DIR = Path("data/static_parquet")
SHAPES = Path("data/marts/route_shapes.parquet")
OUT = Path("data/marts/route_stops.parquet")

# A stop further than this from the route's own path is not a stop on this route.
MAX_STOP_OFFSET_M = 250.0
# Below this agreement between schedule order and geometric order, the shape and the stop list
# are not describing the same journey.
MIN_MONOTONIC_PCT = 90.0

SCHEMA = pa.schema([
    ("route_id", pa.string()),
    ("route_short_name", pa.string()),
    ("shape_id", pa.string()),
    ("stop_id", pa.string()),
    ("stop_name", pa.string()),
    ("stop_sequence", pa.int32()),
    ("ref_point_m", pa.float32()),
    ("offset_m", pa.float32()),
    ("n_stops", pa.int32()),
    ("monotonic_pct", pa.float64()),
    ("usable", pa.bool_()),
])


def register(con: duckdb.DuckDBPyConnection, static_dir: Path, shapes: Path) -> None:
    for name, path in (
        ("dim_trips", static_dir / "dim_trips.parquet"),
        ("dim_stops", static_dir / "dim_stops.parquet"),
        ("fct_stop_times", static_dir / "fct_stop_times.parquet"),
        ("route_shapes", shapes),
    ):
        if not path.exists():
            raise FileNotFoundError(
                f"{path} is missing. Run `python -m analytics.static_gtfs` and "
                "`python -m analytics.route_shapes` first."
            )
        con.execute(f"create view {name} as select * from read_parquet('{path.as_posix()}')")


def stops_per_route(con: duckdb.DuckDBPyConnection) -> list[tuple]:
    """Each route's stop list, taken from the same shape route_shapes chose for it.

    A route's trips do not all call at the same stops -- short workings exist -- so the stop list
    is taken from the trip of the chosen shape that calls at the most stops. That is the full
    working, and a short turn's stops are a subset of it.
    """
    return con.execute("""
        with chosen as (
            select route_id, route_short_name, shape_id, wkt_wgs84
            from route_shapes
            where confidence = 'good'
        ),
        trips_of_shape as (
            select c.route_id, t.trip_id, c.shape_id
            from chosen c join dim_trips t using (route_id, shape_id)
        ),
        stop_counts as (
            select ts.route_id, ts.trip_id, ts.shape_id, count(*) as n_stops,
                   row_number() over (
                       partition by ts.route_id order by count(*) desc, ts.trip_id
                   ) as rn
            from trips_of_shape ts join fct_stop_times st using (trip_id)
            group by 1, 2, 3
        ),
        longest as (select * from stop_counts where rn = 1)
        select c.route_id, c.route_short_name, c.shape_id, c.wkt_wgs84,
               list(st.stop_id      order by st.stop_sequence) as stop_ids,
               list(s.stop_name     order by st.stop_sequence) as stop_names,
               list(st.stop_sequence order by st.stop_sequence) as sequences,
               list(s.stop_lon      order by st.stop_sequence) as lons,
               list(s.stop_lat      order by st.stop_sequence) as lats
        from longest l
        join chosen c using (route_id)
        join fct_stop_times st on st.trip_id = l.trip_id
        join dim_stops s on s.stop_id = st.stop_id
        group by 1, 2, 3, 4
        having count(*) >= 2
        order by c.route_id
    """).fetchall()


def monotonic_share(along: np.ndarray) -> float:
    """What share of consecutive scheduled stops also move forward along the path.

    1.0 means the geometry agrees with the schedule's order everywhere. A low value means the
    shape and the stop list describe different journeys.
    """
    if along.size < 2:
        return 100.0
    return float(100.0 * np.mean(np.diff(along) > 0))


def project_stops(line: LineString, lons: np.ndarray, lats: np.ndarray)\
        -> tuple[np.ndarray, np.ndarray]:
    """(distance along the path, distance from the path), both in metres."""
    x, y = TO_M.transform(lons, lats)
    points = shapely.points(x, y)
    return shapely.line_locate_point(line, points), shapely.distance(line, points)


def build(static_dir: Path = STATIC_DIR, shapes: Path = SHAPES) -> pa.Table:
    con = duckdb.connect(config={"memory_limit": "3GB", "threads": "2"})
    register(con, static_dir, shapes)
    routes = stops_per_route(con)
    con.close()
    log.info("routes with a good path and a stop list: %d", len(routes))

    rows: list[dict] = []
    dropped_far = 0
    for i, (route_id, name, shape_id, wkt, stop_ids, stop_names, seqs, lons, lats) in enumerate(
        routes, 1
    ):
        if i % 250 == 0:
            log.info("  %d / %d", i, len(routes))
        xy = np.asarray(shapely.from_wkt(wkt).coords)
        mx, my = TO_M.transform(xy[:, 0], xy[:, 1])
        line = LineString(np.column_stack([mx, my]))
        along, offset = project_stops(line, np.asarray(lons, float), np.asarray(lats, float))

        near = offset <= MAX_STOP_OFFSET_M
        dropped_far += int((~near).sum())
        if near.sum() < 2:
            continue
        mono = monotonic_share(along[near])
        usable = mono >= MIN_MONOTONIC_PCT
        for j in np.flatnonzero(near):
            rows.append({
                "route_id": route_id,
                "route_short_name": name,
                "shape_id": shape_id,
                "stop_id": stop_ids[j],
                "stop_name": stop_names[j],
                "stop_sequence": int(seqs[j]),
                "ref_point_m": round(float(along[j]), 1),
                "offset_m": round(float(offset[j]), 1),
                "n_stops": int(near.sum()),
                "monotonic_pct": round(mono, 1),
                "usable": bool(usable),
            })
    log.info("stops dropped for sitting over %.0f m from the path: %d", MAX_STOP_OFFSET_M,
             dropped_far)
    return pa.Table.from_pylist(rows, schema=SCHEMA)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--static", type=Path, default=STATIC_DIR)
    ap.add_argument("--shapes", type=Path, default=SHAPES)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    table = build(args.static, args.shapes)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, args.out, compression="zstd")

    df = table.to_pandas()
    if df.empty:
        print("no stops could be placed on any route path")
        return 0
    per_route = df.groupby("route_id").agg(
        stops=("stop_id", "size"), usable=("usable", "first"), mono=("monotonic_pct", "first")
    )
    print(f"{len(df):,} stop placements across {len(per_route):,} routes")
    print(f"  routes whose stop order agrees with the geometry: "
          f"{int(per_route.usable.sum()):,} ({100.0 * per_route.usable.mean():.1f}%)")
    print(f"  median stops per route: {per_route.stops.median():.0f}")
    print(f"  median distance from a stop to the path: {df.offset_m.median():.0f} m")
    usable = df[df.usable]
    if not usable.empty:
        spacing = (
            usable.sort_values(["route_id", "ref_point_m"])
            .groupby("route_id")["ref_point_m"].diff().dropna()
        )
        print(f"  median gap between consecutive stops: {spacing.median():.0f} m "
              f"(the stand-in used a flat 500 m)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
