"""When did each bus pass each point along its route? (linear referencing)

The feed gives positions, not arrivals. This is the plan's arrival inference, with one change
forced by the data: the feed has no stops, so instead of stops the route is cut into reference
**real stops**, taken from the static feed and placed on the official path by
`analytics.route_stops`. Routes whose scheduled stop order disagrees with their shape fall back to
reference points every `--spacing` metres, which is what every route used before the static feed
arrived.

For every consecutive pair of fixes of a trip, with distances along the route d1 -> d2 and times
t1 -> t2, each reference point d with d1 < d <= d2 is crossed at

    t = t1 + (d - d1) * (t2 - t1) / (d2 - d1)

Only forward movement counts (d2 > d1), which is what keeps loops and GPS wobble from inventing
crossings; a point is counted once per trip, because a bus turning at a terminal otherwise crosses
the last points repeatedly; and each crossing carries the fix gap it was interpolated from, so a
crossing guessed across a five-minute hole is never mistaken for a measured one.

Where a route path passes close to itself -- a loop, or an out-and-back on one road -- projecting
a position onto the line is ambiguous: the same physical spot maps to two very different distances
along the route, and a crossing there can be minutes out. Those reference points are found up front
from the geometry alone and marked `ambiguous`; downstream they are excluded from headways. This is
the 1.4% error tail that `analytics.validate_interpolation` turned up.

Swapping reference points for real stops was a change of input, not of method: `crossings_at`
takes the reference distances as data, so the stops went in without the interpolation changing.
The stand-in it replaced was a flat 500 m, and real stops turn out to sit a median 492 m apart
(docs/findings.md section 7), so the aggregate numbers barely moved -- what this buys is a stop
with a name.

    python -m analytics.crossings --out data/marts/crossings.parquet
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import shapely
from pyproj import Transformer
from shapely import LineString

log = logging.getLogger("crossings")

TO_M = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True)

SPACING_M = 500.0
MAX_OFF_ROUTE_M = 200.0  # a fix further than this from the line is not on this route
MAX_GAP_S = 900  # never interpolate across a gap longer than this
CONF_HIGH_S = 90  # gap at or under this: the crossing is measured, not guessed
CONF_MED_S = 300

# A reference point is ambiguous when another stretch of the same path, at least
# AMBIG_SEPARATION_M further along, comes within AMBIG_RADIUS_M of it. The radius is about
# twice the typical path fit error, so a fix landing midway between the two strands is within
# normal error of both; the separation is one reference point, below which a mis-projection
# does not change which point a bus is said to have crossed.
AMBIG_RADIUS_M = 100.0
AMBIG_SEPARATION_M = 500.0
AMBIG_SAMPLE_M = 25.0  # how finely the path is sampled when looking for near-misses

SCHEMA = pa.schema(
    [
        ("service_date", pa.date32()),
        ("route_id", pa.string()),
        ("route_key", pa.string()),
        ("direction_id", pa.int8()),
        ("ref_point_m", pa.float32()),
        ("stop_id", pa.string()),
        ("stop_name", pa.string()),
        ("trip_id", pa.string()),
        ("vehicle_id", pa.string()),
        ("crossing_ts", pa.float64()),
        ("gap_s", pa.int32()),
        ("confidence", pa.string()),
        ("ambiguous", pa.bool_()),
    ]
)


def crossings_for_trip(
    dist: np.ndarray, ts: np.ndarray, spacing: float = SPACING_M, max_gap_s: int = MAX_GAP_S
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Reference points crossed by one trip, at every multiple of `spacing` along the route.

    `dist` and `ts` are one trip's distances along the route and fix times, in time order.
    Returns (ref_point_m, crossing_ts, gap_s).
    """
    if dist.size < 2:
        empty = np.empty(0)
        return empty, empty, empty.astype(np.int64)
    refs = np.arange(spacing, float(np.max(dist)) + spacing, spacing)
    return crossings_at(dist, ts, refs, max_gap_s)


def trip_groups(df: pd.DataFrame):
    """One trajectory per trip *per service date*, which is not the same as per trip id.

    A trip id encodes a route and a departure time -- `3415_22_47_398` is route 3415 leaving at
    22:47 -- so the operator reuses it every day on whichever bus is rostered. Grouping on the id
    alone splices two different evenings into one trajectory running backwards and forwards across
    days. Exactly one id collided at 112,351 trips, so this was invisible until it was looked for,
    and it gets worse with every day recorded.

    Returns the groupby, so callers get `((service_date, trip_id), group)` pairs.
    """
    return df.groupby(["service_date", "trip_id"], sort=False)


def crossings_at(
    dist: np.ndarray, ts: np.ndarray, refs: np.ndarray, max_gap_s: int = MAX_GAP_S
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The same, for an arbitrary set of reference distances along the route.

    `refs` must be sorted ascending; they are distances in metres from the start of the path, so
    they can be multiples of a spacing or the projected positions of real stops. Taking them as
    data rather than computing them from a spacing is what lets stops replace arbitrary points
    without touching the interpolation.
    """
    empty = np.empty(0)
    if dist.size < 2 or refs.size == 0:
        return empty, empty, empty.astype(np.int64)
    d1, d2 = dist[:-1], dist[1:]
    t1, t2 = ts[:-1], ts[1:]
    gap = t2 - t1
    # Forward steps only, and never across a hole in the data.
    ok = (d2 > d1) & (gap > 0) & (gap <= max_gap_s)
    if not ok.any():
        return empty, empty, empty.astype(np.int64)
    d1, d2, t1, t2, gap = d1[ok], d2[ok], t1[ok], t2[ok], gap[ok]

    # A step (d1, d2] crosses every reference point r with d1 < r <= d2. side="right" on both
    # ends gives exactly that half-open interval, which is what stops a point sitting exactly on
    # a fix from being counted by both of the steps that meet there.
    lo = np.searchsorted(refs, d1, side="right")
    hi = np.searchsorted(refs, d2, side="right")
    counts = np.maximum(hi - lo, 0)
    if counts.sum() == 0:
        return empty, empty, empty.astype(np.int64)
    step = np.repeat(np.arange(counts.size), counts)
    offset = np.arange(counts.sum()) - np.repeat(np.cumsum(counts) - counts, counts)
    ref = refs[lo[step] + offset]
    frac = (ref - d1[step]) / (d2[step] - d1[step])
    cross_ts = t1[step] + frac * gap[step]
    gap_s = gap[step].astype(np.int64)

    # A trip passes a point once. At a terminal a bus manoeuvres back and forth and would
    # otherwise cross the last points several times, so keep the first crossing of each.
    _, first = np.unique(ref, return_index=True)
    first.sort()  # np.unique orders by value; restore time order
    return ref[first], cross_ts[first], gap_s[first]


def ambiguous_points(
    line: LineString,
    spacing: float = SPACING_M,
    radius_m: float = AMBIG_RADIUS_M,
    separation_m: float = AMBIG_SEPARATION_M,
    sample_m: float = AMBIG_SAMPLE_M,
) -> np.ndarray:
    """Which reference points of this path sit near another stretch of the same path?

    Returns the ambiguous reference distances in metres. A path that passes within `radius_m`
    of itself, measured between places at least `separation_m` apart along it, cannot be used
    to say where a nearby bus is: `line_locate_point` picks the nearer strand, and which one is
    nearer is decided by a few metres of GPS noise.
    """
    return ambiguous_among(
        line, np.arange(spacing, line.length + 1e-9, spacing), radius_m, separation_m, sample_m
    )


def ambiguous_among(
    line: LineString,
    refs: np.ndarray,
    radius_m: float = AMBIG_RADIUS_M,
    separation_m: float = AMBIG_SEPARATION_M,
    sample_m: float = AMBIG_SAMPLE_M,
) -> np.ndarray:
    """The same test, for an arbitrary set of reference distances -- real stops, for instance."""
    length = line.length
    if refs.size == 0:
        return refs
    # Sample the whole path, then ask each reference point for its closest sample that is far
    # away along the line. Both arrays are small (a 35 km route samples to ~1,400 points), so
    # the full distance matrix is cheaper than building an index.
    samples = np.arange(0.0, length + sample_m, sample_m)
    sxy = shapely.get_coordinates(shapely.line_interpolate_point(line, samples))
    rxy = shapely.get_coordinates(shapely.line_interpolate_point(line, refs))
    far = np.abs(refs[:, None] - samples[None, :]) >= separation_m
    if not far.any():
        return np.empty(0)
    d2 = (rxy[:, None, 0] - sxy[None, :, 0]) ** 2 + (rxy[:, None, 1] - sxy[None, :, 1]) ** 2
    nearest = np.where(far, d2, np.inf).min(axis=1)
    return refs[nearest <= radius_m**2]


def _confidence(gap_s: np.ndarray) -> np.ndarray:
    return np.where(gap_s <= CONF_HIGH_S, "high", np.where(gap_s <= CONF_MED_S, "medium", "low"))


def load_stops(
    con: duckdb.DuckDBPyConnection, stops_path: str
) -> dict[str, tuple[np.ndarray, list[str], list[str]]]:
    """Each route's usable stops as (distance along the path, stop_id, stop_name), in path order.

    Only routes whose scheduled stop order agrees with the geometry are returned -- 99.5% of them.
    A route left out falls back to the 500 m stand-in, because measuring a headway at stops the
    shape disagrees about would pair the wrong buses.

    Sorted by distance, not by `stop_sequence`: `crossings_at` needs ascending references, and on
    an agreeing route the two orders are the same anyway.
    """
    if not Path(stops_path).exists():
        log.warning("%s is missing; falling back to reference points every %.0f m",
                    stops_path, SPACING_M)
        return {}
    rows = con.execute(f"""
        select route_id,
               list(ref_point_m order by ref_point_m) as along,
               list(stop_id     order by ref_point_m) as ids,
               list(stop_name   order by ref_point_m) as names
        from read_parquet('{stops_path}')
        where usable
        group by 1
    """).fetchall()
    return {r[0]: (np.asarray(r[1], dtype=float), list(r[2]), list(r[3])) for r in rows}


def build(
    con: duckdb.DuckDBPyConnection,
    silver_glob: str,
    geometry_path: str,
    spacing: float,
    stops_path: str | None = None,
) -> pa.Table:
    routes = con.execute(
        f"SELECT route_id, route_key, direction_id, wkt_wgs84 "
        f"FROM read_parquet('{geometry_path}') "
        "WHERE confidence = 'good' ORDER BY route_id"
    ).fetchall()
    log.info("%d route directions with a usable official path", len(routes))
    stops_by_route = load_stops(con, stops_path) if stops_path else {}
    if stops_path:
        log.info("%d routes have a usable stop list", len(stops_by_route))
    # Materialise once and sort by route: a view would rescan every parquet file for each of
    # the thousand-odd routes, which is what made a full build take the best part of an hour.
    log.info("materialising fixes ...")
    con.execute(f"""
        CREATE OR REPLACE TABLE fixes AS
        SELECT route_id, service_date, trip_id, vehicle_id, vehicle_ts, lat, lon
        FROM read_parquet('{silver_glob}', hive_partitioning=true)
        WHERE reject_reason IS NULL AND route_id IS NOT NULL
        ORDER BY route_id, trip_id, vehicle_ts
    """)
    log.info("fixes: %s rows", f"{con.execute('SELECT count(*) FROM fixes').fetchone()[0]:,}")

    chunks: list[pa.Table] = []
    total = off_route = 0
    n_ambig_pts = n_ref_pts = n_stop_routes = 0
    for i, (route_id, route_key, direction_id, wkt) in enumerate(routes, 1):
        line_wgs = shapely.from_wkt(wkt)
        line = LineString([TO_M.transform(x, y) for x, y in line_wgs.coords])
        stop_list = stops_by_route.get(route_id)
        if stop_list is not None:
            route_refs, stop_ids, stop_names = stop_list
            at_stops = True
        else:
            # The stand-in: a point every `spacing` metres. Used for routes with no usable stop
            # list, and when no stop file is given at all.
            route_refs = np.arange(spacing, line.length + 1e-9, spacing)
            stop_ids = stop_names = None
            at_stops = False
        if route_refs.size == 0:
            continue
        # Matched on index, not on metres: a float distance never compares equal twice.
        ambig_idx = np.flatnonzero(
            np.isin(route_refs, ambiguous_among(line, route_refs))
        )
        ambig = set(ambig_idx.tolist())
        n_ambig_pts += len(ambig)
        n_ref_pts += int(route_refs.size)
        n_stop_routes += int(at_stops)
        df = con.execute(
            "SELECT service_date, trip_id, vehicle_id, vehicle_ts, lat, lon FROM fixes "
            "WHERE route_id = ? ORDER BY service_date, trip_id, vehicle_ts",
            [route_id],
        ).df()
        if df.empty:
            continue
        xs, ys = TO_M.transform(df["lon"].to_numpy(), df["lat"].to_numpy())
        pts = shapely.points(xs, ys)
        on_route = shapely.distance(line, pts) <= MAX_OFF_ROUTE_M
        off_route += int((~on_route).sum())
        total += len(df)
        df = df[on_route]
        if df.empty:
            continue
        df = df.assign(dist=shapely.line_locate_point(line, pts[on_route]))

        refs, tss, gaps, trips, vehs, dates = [], [], [], [], [], []
        for (_date, trip_id), g in trip_groups(df):
            r, t, gp = crossings_at(
                g["dist"].to_numpy(), g["vehicle_ts"].to_numpy(dtype=np.float64), route_refs
            )
            if r.size:
                refs.append(r)
                tss.append(t)
                gaps.append(gp)
                trips.append(np.full(r.size, trip_id))
                vehs.append(np.full(r.size, g["vehicle_id"].iloc[0]))
                dates.append(np.full(r.size, g["service_date"].iloc[0]))
        if not refs:
            continue
        ref_all, gap_all = np.concatenate(refs), np.concatenate(gaps)
        # Which reference each crossing landed on, so the stop's name and its ambiguity flag can
        # be looked up without comparing floats.
        idx_all = np.searchsorted(route_refs, ref_all)
        chunks.append(
            pa.Table.from_pydict(
                {
                    "service_date": pa.array(np.concatenate(dates), pa.date32()),
                    "route_id": pa.array(np.full(ref_all.size, route_id), pa.string()),
                    "route_key": pa.array(np.full(ref_all.size, route_key), pa.string()),
                    # A Python list, not np.full: 40 routes carry no UP/DOWN suffix and so
                    # have a null direction, which an int8 numpy array cannot hold.
                    "direction_id": pa.array([direction_id] * ref_all.size, pa.int8()),
                    "ref_point_m": pa.array(ref_all, pa.float32()),
                    "stop_id": pa.array(
                        [stop_ids[k] for k in idx_all] if stop_ids else [None] * ref_all.size,
                        pa.string(),
                    ),
                    "stop_name": pa.array(
                        [stop_names[k] for k in idx_all] if stop_names else [None] * ref_all.size,
                        pa.string(),
                    ),
                    "trip_id": pa.array(np.concatenate(trips), pa.string()),
                    "vehicle_id": pa.array(np.concatenate(vehs), pa.string()),
                    "crossing_ts": pa.array(np.concatenate(tss), pa.float64()),
                    "gap_s": pa.array(gap_all, pa.int32()),
                    "confidence": pa.array(_confidence(gap_all), pa.string()),
                    "ambiguous": pa.array(
                        np.isin(idx_all, list(ambig)) if ambig else np.zeros(ref_all.size, bool),
                        pa.bool_(),
                    ),
                },
                schema=SCHEMA,
            )
        )
        if i % 200 == 0:
            log.info("  %d/%d routes, %d crossings so far", i, len(routes),
                     sum(c.num_rows for c in chunks))

    if total:
        log.info("off-route fixes dropped: %d of %d (%.2f%%)", off_route, total,
                 100 * off_route / total)
    if n_ref_pts:
        log.info("reference points where the path passes close to itself: %d of %d (%.2f%%)",
                 n_ambig_pts, n_ref_pts, 100 * n_ambig_pts / n_ref_pts)
    log.info("routes measured at real stops: %d of %d (the rest fall back to every %.0f m)",
             n_stop_routes, len(routes), spacing)
    return pa.concat_tables(chunks) if chunks else SCHEMA.empty_table()


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--silver", default="data/silver/**/*.parquet")
    ap.add_argument("--geometry", default="data/marts/route_shapes.parquet")
    ap.add_argument("--out", default="data/marts/crossings.parquet")
    ap.add_argument("--spacing", type=float, default=SPACING_M,
                    help="fallback spacing for routes with no usable stop list")
    ap.add_argument("--stops", default="data/marts/route_stops.parquet",
                    help="real stops to measure at; --no-stops to use the spacing everywhere")
    ap.add_argument("--no-stops", dest="stops", action="store_const", const=None)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    con = duckdb.connect()
    con.execute("PRAGMA threads=2")
    table = build(con, args.silver, args.geometry, args.spacing, args.stops)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, args.out, compression="zstd")
    log.info("wrote %s: %d crossings", args.out, table.num_rows)
    if table.num_rows:
        con.register("c", table)
        for row in con.execute(
            "SELECT confidence, count(*) n, round(100.0 * count(*) / sum(count(*)) OVER (), 1) pct "
            "FROM c GROUP BY 1 ORDER BY 2 DESC"
        ).fetchall():
            log.info("  %-7s %9d  %s%%", *row)


if __name__ == "__main__":
    main()
