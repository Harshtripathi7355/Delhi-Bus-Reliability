"""The official route paths from the static feed, and how far the buses stray from them.

`analytics/route_geometry.py` had to derive each route's path from the buses themselves, because
the realtime feed ships no shapes. The static feed ships 3,498 of them. This module takes the
official path for each route the feed actually publishes and measures the observed positions
against it, which is the first check in this project against something other than itself.

A route can carry several shapes -- a short working, a diversion, a depot run. The shape used by
the most scheduled trips is taken as the route's path; `n_shapes` records how many it had, so a
route whose shapes disagree can be told apart from one with a single canonical path.

Fit is measured exactly as route_geometry.py measures it, so the two are comparable: the distance
from each observed fix to the path, counting only fixes whose projection falls inside the path's
extent, because a bus running past either terminus is longer, not wrong.

    python -m analytics.route_shapes --out data/marts/route_shapes.parquet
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

log = logging.getLogger("route_shapes")

TO_M = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True)

STATIC_DIR = Path("data/static_parquet")
SILVER_GLOB = "data/silver/**/*.parquet"
OUT = Path("data/marts/route_shapes.parquet")

SIMPLIFY_M = 25.0
GOOD_FIT_M = 150.0
# Enough fixes to pin down a median without reading a whole busy route into memory.
# Enough to pin a median and a p90 distance to the path many times over, and small enough that
# every route's sample together stays well inside the laptop's memory however long the recording
# runs. It was 20,000, which was comfortable at 6.5M fixes and not at 57.7M.
FIT_SAMPLE_FIXES = 4_000
MIN_FIXES_FOR_FIT = 20

SCHEMA = pa.schema([
    ("route_id", pa.string()),
    ("route_key", pa.string()),
    ("direction_id", pa.int8()),
    ("route_short_name", pa.string()),
    ("shape_id", pa.string()),
    ("n_shapes", pa.int32()),
    ("n_trips_scheduled", pa.int32()),
    ("n_fixes_observed", pa.int32()),
    ("n_fixes_in_extent", pa.int32()),
    ("length_m", pa.float64()),
    ("median_fit_m", pa.float64()),
    ("p90_fit_m", pa.float64()),
    ("pct_within_150m", pa.float64()),
    ("confidence", pa.string()),
    ("wkt_wgs84", pa.string()),
])


def register(con: duckdb.DuckDBPyConnection, static_dir: Path, silver_glob: str) -> None:
    for table in ("dim_routes", "dim_trips", "dim_shapes"):
        path = static_dir / f"{table}.parquet"
        if not path.exists():
            raise FileNotFoundError(
                f"{path} is missing. Run `python -m analytics.static_gtfs` first."
            )
        con.execute(f"create view {table} as select * from read_parquet('{path.as_posix()}')")
    con.execute(f"create view fixes as select * from read_parquet('{silver_glob}')")


def chosen_shapes(con: duckdb.DuckDBPyConnection) -> list[tuple]:
    """One row per observed route: its dominant shape and the counts that justify the choice.

    Restricted to routes that were actually seen, because a path for a route no bus reported is
    not evidence of anything.
    """
    return con.execute("""
        with observed as (
            select route_id, count(*) as n_fixes
            from fixes
            group by 1
        ),
        per_shape as (
            select route_id, shape_id, count(*) as trips
            from dim_trips
            where shape_id is not null and shape_id <> ''
            group by 1, 2
        ),
        ranked as (
            select *,
                   count(*)    over (partition by route_id) as n_shapes,
                   row_number() over (partition by route_id order by trips desc, shape_id) as rn
            from per_shape
        )
        select r.route_id, d.route_key, d.direction_id, d.route_short_name,
               r.shape_id, r.n_shapes, r.trips, o.n_fixes, s.wkt_wgs84
        from ranked r
        join observed  o using (route_id)
        join dim_routes d using (route_id)
        join dim_shapes s using (shape_id)
        where r.rn = 1
        order by o.n_fixes desc
    """).fetchall()


def to_metres(line: LineString) -> LineString:
    xy = np.asarray(line.coords)
    x, y = TO_M.transform(xy[:, 0], xy[:, 1])
    return LineString(np.column_stack([x, y]))


def fit(path: LineString, lon: np.ndarray, lat: np.ndarray) -> tuple[int, float, float, float]:
    """Median and p90 distance from the observed fixes to the path, and the share within 150 m.

    Returns the count of fixes that counted, so a route judged on a handful can be spotted.
    """
    x, y = TO_M.transform(lon, lat)
    points = shapely.points(x, y)
    along = shapely.line_locate_point(path, points)
    inside = (along > 0) & (along < path.length)
    if inside.sum() < MIN_FIXES_FOR_FIT:
        return int(inside.sum()), float("nan"), float("nan"), float("nan")
    d = shapely.distance(path, points[inside])
    return (
        int(inside.sum()),
        float(np.median(d)),
        float(np.quantile(d, 0.9)),
        float(100.0 * np.mean(d <= GOOD_FIT_M)),
    )


def observed_fixes(
    con: duckdb.DuckDBPyConnection, max_per_route: int = FIT_SAMPLE_FIXES
) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """At most ``max_per_route`` evenly spaced positions per route, grouped by route.

    One query per route against the parquet glob meant 2,247 scans of the same files, so this
    reads once and slices. The sampling is in SQL rather than in NumPy afterwards, and that part
    is not an optimisation -- it is what lets the module survive a long recording. Pulling every
    fix first meant materialising one NumPy row per fix: fine at the 6.5M of a day or two, but
    after a week it is 57.7M, with route_id as 57.7M Python strings. On a 16 GB laptop that runs
    the machine out of memory, and the way it announces itself is a bare GEOSException with no
    message from a later shapely call, on a geometry that is perfectly valid -- an allocation
    failure wearing a geometry error's clothes. DuckDB spills to disk; NumPy does not.

    The stride is the same ``n // max + 1`` the caller used to apply, so a route is still
    represented along its whole length instead of over-weighting one busy stretch. Ordering by
    time within the route makes which fixes survive deterministic, which it was not before.
    """
    cols = con.execute(f"""
        select route_id, lon, lat
        from (
            select route_id, lon, lat,
                   row_number() over (partition by route_id order by vehicle_ts) - 1 as rn,
                   count(*)     over (partition by route_id)                         as n
            from fixes
        )
        where rn % (n // {int(max_per_route)} + 1) = 0
        order by route_id
    """).fetchnumpy()
    route = cols["route_id"].astype(str)
    lon, lat = cols["lon"], cols["lat"]
    edges = np.flatnonzero(np.r_[True, route[1:] != route[:-1], True])
    return {
        route[lo]: (lon[lo:hi], lat[lo:hi])
        for lo, hi in zip(edges[:-1], edges[1:], strict=True)
    }


def build(static_dir: Path = STATIC_DIR, silver_glob: str = SILVER_GLOB) -> pa.Table:
    con = duckdb.connect(config={"memory_limit": "3GB", "threads": "2"})
    register(con, static_dir, silver_glob)
    rows = chosen_shapes(con)
    log.info("routes with an official shape and at least one observed fix: %d", len(rows))
    fixes = observed_fixes(con)

    out: list[dict] = []
    for i, (route_id, key, direction, short_name, shape_id, n_shapes, trips, n_fixes,
            wkt) in enumerate(rows, 1):
        if i % 250 == 0:
            log.info("  %d / %d", i, len(rows))
        path = to_metres(shapely.from_wkt(wkt)).simplify(SIMPLIFY_M)
        if path.length <= 0:
            continue
        # Already capped at FIT_SAMPLE_FIXES and evenly spaced, by observed_fixes' query.
        lon, lat = fixes.get(route_id, (np.empty(0), np.empty(0)))
        n_in, median_fit, p90_fit, within = fit(path, lon, lat)
        good = n_in >= MIN_FIXES_FOR_FIT and median_fit <= GOOD_FIT_M and within >= 80
        out.append({
            "route_id": route_id,
            "route_key": key,
            "direction_id": direction,
            "route_short_name": short_name,
            "shape_id": shape_id,
            "n_shapes": int(n_shapes),
            "n_trips_scheduled": int(trips),
            "n_fixes_observed": int(n_fixes),
            "n_fixes_in_extent": n_in,
            "length_m": round(path.length, 1),
            "median_fit_m": None if np.isnan(median_fit) else round(median_fit, 1),
            "p90_fit_m": None if np.isnan(p90_fit) else round(p90_fit, 1),
            "pct_within_150m": None if np.isnan(within) else round(within, 1),
            "confidence": "good" if good else ("thin" if n_in < MIN_FIXES_FOR_FIT else "low"),
            "wkt_wgs84": shapely.to_wkt(
                LineString(np.column_stack(TO_M.transform(
                    *np.asarray(path.coords).T, direction="INVERSE"))),
                rounding_precision=6,
            ),
        })
    con.close()
    return pa.Table.from_pylist(out, schema=SCHEMA)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--static", type=Path, default=STATIC_DIR)
    ap.add_argument("--silver", default=SILVER_GLOB)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    table = build(args.static, args.silver)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, args.out, compression="zstd")

    df = table.to_pandas()
    good = (df.confidence == "good").sum()
    print(f"{len(df):,} routes with an official path; {good:,} fit the observations well")
    if good:
        fine = df[df.confidence == "good"]
        print(f"  median fix-to-path distance: {fine.median_fit_m.median():.0f} m")
        print(f"  total published length:      {df.length_m.sum() / 1000:,.0f} km")
    return 0


if __name__ == "__main__":
    sys.exit(main())
