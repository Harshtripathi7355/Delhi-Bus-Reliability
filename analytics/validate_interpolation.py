"""How wrong is the interpolated crossing time? Measured by holding fixes out.

Ground truth for a bus arrival would mean standing at a stop with a notebook. Short of that, the
interpolation can still be held to account using the data itself:

1. take trips that report densely (a fix about every 30 s);
2. compute crossing times from **all** their fixes -- the reference;
3. throw away every second fix, or two in three, and compute the crossings again;
4. compare. The difference is the error the interpolation makes when fixes arrive that far apart.

This measures the method, not the feed: it says how much of the error in a crossing time comes from
interpolating across a gap, which is exactly what decides whether a 'medium' confidence crossing is
usable. It cannot catch an error the feed and the method share.

One such error has since been ruled out from outside: the route path. Crossings are now measured
along the operator's own published shape, and the observed positions sit a median 10 m from it
(`analytics/route_shapes.py`), so the line itself is not wrong. What is still unchecked is whether
a crossing *time* matches a bus a human saw arrive. Only a person at a bus stop can settle that.

    python -m analytics.validate_interpolation --out docs/validation.md
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import shapely
from pyproj import Transformer
from shapely import LineString

from analytics.crossings import (
    MAX_OFF_ROUTE_M,
    SPACING_M,
    ambiguous_among,
    crossings_at,
    load_stops,
    trip_groups,
)

log = logging.getLogger("validate")

TO_M = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True)

MAX_DENSE_GAP_S = 45  # a trip only counts as dense if every gap is at most this
MIN_DENSE_FIXES = 40
KEEP_EVERY = (2, 3)  # drop every other fix, then two in three


def compare_trip(
    dist: np.ndarray, ts: np.ndarray, keep_every: int, refs: np.ndarray,
    ambig: set[int] | None = None,
) -> pd.DataFrame:
    """Reference crossings vs crossings from every `keep_every`-th fix, joined on the point."""
    ref_p, ref_t, _ = crossings_at(dist, ts, refs)
    sp_p, sp_t, sp_gap = crossings_at(dist[::keep_every], ts[::keep_every], refs)
    if ref_p.size == 0 or sp_p.size == 0:
        return pd.DataFrame()
    ref = pd.DataFrame({"ref_point_m": ref_p, "t_ref": ref_t})
    sparse = pd.DataFrame({"ref_point_m": sp_p, "t_sparse": sp_t, "gap_s": sp_gap})
    both = ref.merge(sparse, on="ref_point_m", how="inner")
    both["abs_err_s"] = (both["t_sparse"] - both["t_ref"]).abs()
    both["keep_every"] = keep_every
    idx = np.searchsorted(refs, both["ref_point_m"].to_numpy())
    both["ambiguous"] = np.isin(idx, list(ambig)) if ambig else False
    return both


def run(silver_glob: str, geometry_path: str, max_routes: int, spacing: float,
        stops_path: str | None = None) -> pd.DataFrame:
    con = duckdb.connect()
    con.execute("PRAGMA threads=2")
    routes = con.execute(
        f"SELECT route_id, wkt_wgs84 FROM read_parquet('{geometry_path}') "
        f"WHERE confidence = 'good' ORDER BY n_fixes_observed DESC LIMIT {max_routes}"
    ).fetchall()
    con.execute(f"""
        CREATE OR REPLACE TABLE fixes AS
        SELECT service_date, route_id, trip_id, vehicle_ts, lat, lon
        FROM read_parquet('{silver_glob}', hive_partitioning=true)
        WHERE reject_reason IS NULL AND route_id IS NOT NULL
        ORDER BY route_id, service_date, trip_id, vehicle_ts
    """)
    # The same stops the pipeline measures at, so this validates what ships rather than a
    # spacing nothing uses any more.
    stops_by_route = load_stops(con, stops_path) if stops_path else {}

    out: list[pd.DataFrame] = []
    dense_trips = 0
    for route_id, wkt in routes:
        line = LineString([TO_M.transform(x, y) for x, y in shapely.from_wkt(wkt).coords])
        stop_list = stops_by_route.get(route_id)
        route_refs = (
            stop_list[0] if stop_list is not None
            else np.arange(spacing, line.length + 1e-9, spacing)
        )
        if route_refs.size == 0:
            continue
        ambig = set(
            np.flatnonzero(np.isin(route_refs, ambiguous_among(line, route_refs))).tolist()
        )
        df = con.execute(
            "SELECT service_date, trip_id, vehicle_ts, lat, lon FROM fixes "
            "WHERE route_id = ? ORDER BY service_date, trip_id, vehicle_ts",
            [route_id],
        ).df()
        if df.empty:
            continue
        xs, ys = TO_M.transform(df["lon"].to_numpy(), df["lat"].to_numpy())
        pts = shapely.points(xs, ys)
        on_route = shapely.distance(line, pts) <= MAX_OFF_ROUTE_M
        df = df[on_route].assign(dist=shapely.line_locate_point(line, pts[on_route]))
        for _key, g in trip_groups(df):
            ts = g["vehicle_ts"].to_numpy(dtype=np.float64)
            if ts.size < MIN_DENSE_FIXES or np.diff(ts).max() > MAX_DENSE_GAP_S:
                continue
            dense_trips += 1
            for keep in KEEP_EVERY:
                res = compare_trip(g["dist"].to_numpy(), ts, keep, route_refs, ambig)
                if not res.empty:
                    out.append(res)
    log.info("%d densely reported trips compared", dense_trips)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def report(df: pd.DataFrame, dense_trips_note: str = "") -> str:
    lines = ["# How accurate are the interpolated crossing times?\n",
             "Auto-generated by `python -m analytics.validate_interpolation`. "
             "Method and caveats: the module docstring.\n"]
    if df.empty:
        return "\n".join([*lines, "No densely reported trips were found to compare.\n"])

    lines.append(f"Compared **{len(df):,}** crossings"
                 f"{dense_trips_note} against the same crossings computed from every fix.\n")
    lines.append("## Error by how far apart the remaining fixes were\n")
    bands = pd.cut(df["gap_s"], [0, 60, 90, 120, 180, 300, 10_000],
                   labels=["<=60 s", "61-90 s", "91-120 s", "121-180 s", "181-300 s", ">300 s"])
    g = df.groupby(bands, observed=True)["abs_err_s"]
    tbl = pd.DataFrame({
        "crossings": g.size(),
        "mean error (s)": g.mean().round(1),
        "median (s)": g.median().round(1),
        "p90 (s)": g.quantile(0.9).round(1),
        "worst (s)": g.max().round(1),
    })
    lines.append(tbl.to_markdown())
    lines.append("\n## How the error is spread\n")
    overall = df["abs_err_s"]
    within = pd.DataFrame(
        {"crossings within": [f"{100 * (overall <= t).mean():.2f}%" for t in (5, 15, 30, 60, 300)]},
        index=["5 s", "15 s", "30 s", "60 s", "300 s"],
    )
    lines.append(within.to_markdown())
    lines.append("\n## Points where the path passes close to itself\n")
    amb = df["ambiguous"]
    lines.append(
        "`analytics.crossings` marks a reference point `ambiguous` when another stretch of the "
        "same path comes within 100 m of it, at least one reference point further along. A "
        "position there cannot be placed on one strand or the other, and the pipeline drops "
        "those crossings before computing headways. This is what that flag is worth.\n"
    )
    def stats(err: pd.Series) -> dict[str, object]:
        if err.empty:
            return {"crossings": 0, "share of all": "0.00%", "mean error (s)": float("nan"),
                    "median (s)": float("nan"), "p99 (s)": float("nan"), "over 60 s": "-"}
        return {
            "crossings": len(err),
            "share of all": f"{100 * len(err) / len(df):.2f}%",
            "mean error (s)": round(err.mean(), 1),
            "median (s)": round(err.median(), 1),
            "p99 (s)": round(err.quantile(0.99), 1),
            "over 60 s": f"{100 * (err > 60).mean():.2f}%",
        }

    split = pd.DataFrame(
        [stats(df.loc[~amb, "abs_err_s"]), stats(df.loc[amb, "abs_err_s"])],
        index=["kept", "dropped as ambiguous"],
    )
    lines.append(split.to_markdown())

    lines.append("\n## Overall\n")
    conf = df[df["gap_s"] <= 90]["abs_err_s"]
    tail = overall > 60
    kept = df.loc[~amb, "abs_err_s"]
    kept_tail = kept > 60
    caught = 100 * (amb & tail).sum() / tail.sum() if tail.any() else 0.0
    lines.append(
        f"- Median absolute error: **{overall.median():.1f} s**; "
        f"p90 {overall.quantile(0.9):.1f} s.\n"
        f"- Mean is **{overall.mean():.1f} s**, well above the median, because of a thin tail: "
        f"**{100 * tail.mean():.2f}%** of crossings are off by over a minute and the worst is "
        f"{overall.max():.0f} s.\n"
        f"- **{caught:.1f}%** of that tail sits on points flagged ambiguous, which the pipeline "
        f"drops. On what it keeps the mean falls to **{kept.mean():.1f} s** and the tail to "
        f"**{100 * kept_tail.mean():.2f}%**, with p99 {kept.quantile(0.99):.1f} s.\n"
        f"- Restricted to the gaps the pipeline calls `high` confidence (at most 90 s): "
        f"median {conf.median():.1f} s, p90 {conf.quantile(0.9):.1f} s.\n"
        f"- Headways are differences of two crossing times, so an error of e seconds in each "
        f"moves a headway by at most 2e; against a median headway of about 14 minutes that is "
        f"well inside the noise.\n"
    )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--silver", default="data/silver/**/*.parquet")
    ap.add_argument("--geometry", default="data/marts/route_shapes.parquet")
    ap.add_argument("--max-routes", type=int, default=60)
    ap.add_argument("--spacing", type=float, default=SPACING_M,
                    help="fallback spacing for routes with no usable stop list")
    ap.add_argument("--stops", default="data/marts/route_stops.parquet")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    df = run(args.silver, args.geometry, args.max_routes, args.spacing, args.stops)
    text = report(df, f" from the {args.max_routes} busiest route directions")
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
        log.info("wrote %s", args.out)
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(text)


if __name__ == "__main__":
    main()
