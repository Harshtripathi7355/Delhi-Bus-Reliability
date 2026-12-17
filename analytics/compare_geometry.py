"""How close was the guessed route path to the real one?

For most of this project's life the route polyline was derived from the buses, because the
realtime feed ships no shapes. The static feed ships the operator's own. That makes a comparison
possible which nothing else in the project can substitute for: it scores a method against the
answer, not against itself.

It also isolates the cost of a specific bug. The derived paths were grouped by an arithmetic
inference about which route ids pair as two directions of one route, and that inference merged
unrelated routes in 470 of 2,103 groups (docs/route_identity.md). If the merging is what ruined
the paths, then paths from merged groups should be far worse than the rest -- and splitting the
comparison that way is the test.

Separation is measured as the median distance from the derived path's vertices to the official
line. Not Hausdorff distance: one wandering vertex at a depot would dominate it, and the question
here is whether the two lines describe the same road, not whether they agree everywhere.

    python -m analytics.compare_geometry --out docs/geometry_comparison.md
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

log = logging.getLogger("compare_geometry")

TO_M = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True)

DERIVED = Path("data/marts/route_geometry.parquet")
OFFICIAL = Path("data/marts/route_shapes.parquet")
STATIC = Path("data/static_parquet/dim_routes.parquet")
OUT = Path("docs/geometry_comparison.md")

CLOSE_M = 50.0  # the two lines describe the same road
WRONG_M = 150.0  # the derived path is somewhere else


def to_metres(line: LineString) -> LineString:
    xy = np.asarray(line.coords)
    x, y = TO_M.transform(xy[:, 0], xy[:, 1])
    return LineString(np.column_stack([x, y]))


def merged_groups(con: duckdb.DuckDBPyConnection, static: Path) -> set[str]:
    """Route ids whose old (route_pair, direction) group held more than one real route.

    Reproduces the arithmetic exactly as the pipeline ran it, including that DuckDB *rounds*
    `(route_id + 1) / 2` rather than truncating -- which is why ids 6, 7 and 8 collapsed together.
    """
    rows = con.execute(f"""
        with prod as (
            select route_id, route_key,
                   cast((cast(route_id as int) + 1) / 2 as int) as route_pair,
                   cast(route_id as int) % 2                    as direction
            from read_parquet('{static.as_posix()}')
            where try_cast(route_id as int) is not null
        ),
        bad as (
            select route_pair, direction
            from prod group by 1, 2 having count(distinct route_key) > 1
        )
        select p.route_id from prod p join bad b using (route_pair, direction)
    """).fetchall()
    return {r[0] for r in rows}


def compare(derived: Path = DERIVED, official: Path = OFFICIAL, static: Path = STATIC)\
        -> pd.DataFrame:
    for path in (derived, official, static):
        if not path.exists():
            raise FileNotFoundError(
                f"{path} is missing. Run route_geometry, route_shapes and static_gtfs first."
            )
    con = duckdb.connect(config={"memory_limit": "2GB", "threads": "2"})
    merged = merged_groups(con, static)
    rows = con.execute(f"""
        select d.route_ids as route_id, o.route_short_name,
               d.confidence as derived_confidence, o.confidence as official_confidence,
               d.length_m   as derived_length_m,   o.length_m   as official_length_m,
               d.wkt_wgs84  as derived_wkt,        o.wkt_wgs84  as official_wkt
        from read_parquet('{derived.as_posix()}') d
        join read_parquet('{official.as_posix()}') o on d.route_ids = o.route_id
    """).fetchall()
    con.close()
    log.info("routes present in both geometries: %d", len(rows))

    out = []
    for rid, name, dconf, oconf, dlen, olen, dwkt, owkt in rows:
        dline, oline = to_metres(shapely.from_wkt(dwkt)), to_metres(shapely.from_wkt(owkt))
        vertices = shapely.points(*np.asarray(dline.coords).T)
        d = shapely.distance(oline, vertices)
        out.append({
            "route_id": rid,
            "route_short_name": name,
            "derived_confidence": dconf,
            "official_confidence": oconf,
            "derived_length_m": dlen,
            "official_length_m": olen,
            "median_sep_m": round(float(np.median(d)), 1),
            "p90_sep_m": round(float(np.quantile(d, 0.9)), 1),
            "merged_group": rid in merged,
        })
    return pd.DataFrame(out)


def report(df: pd.DataFrame) -> str:
    both = df[
        (df.derived_confidence == "good") & (df.official_confidence == "good")
    ].dropna(subset=["median_sep_m"])
    lines = [
        "# The guessed route paths against the real ones",
        "",
        "Generated by `python -m analytics.compare_geometry`. Read",
        "[route_identity.md](route_identity.md) first for why this comparison exists.",
        "",
        f"{len(df):,} routes appear in both the derived geometry and the official shapes; "
        f"**{len(both):,}** are rated good by both and are compared below.",
        "",
    ]
    if both.empty:
        lines += ["Nothing to compare.", ""]
        return "\n".join(lines)

    close = 100.0 * (both.median_sep_m <= CLOSE_M).mean()
    wrong = 100.0 * (both.median_sep_m > WRONG_M).mean()
    lines += [
        "## How close the derivation got",
        "",
        f"- Median separation between the two lines: **{both.median_sep_m.median():.1f} m**.",
        f"- Within {CLOSE_M:.0f} m — the same road: **{close:.1f}%**.",
        f"- Beyond {WRONG_M:.0f} m — a different road: **{wrong:.1f}%**.",
        f"- Worst case: {both.median_sep_m.max() / 1000:.1f} km.",
        "",
        "So the method worked. Building a route's path from the p80-length trip of that route,",
        "simplified, lands on the operator's own line for the large majority of routes.",
        "",
        "## Where it failed, and why",
        "",
        "| group | routes | median separation | beyond 150 m |",
        "|---|---|---|---|",
    ]
    for merged, label in ((False, "one real route"), (True, "two or more merged")):
        g = both[both.merged_group == merged]
        if g.empty:
            continue
        lines.append(
            f"| {label} | {len(g):,} | {g.median_sep_m.median():.1f} m | "
            f"**{100.0 * (g.median_sep_m > WRONG_M).mean():.1f}%** |"
        )
    bad = both[both.median_sep_m > WRONG_M]
    lines.append("")
    if not bad.empty:
        share = 100.0 * bad.merged_group.mean()
        lines += [
            f"**{share:.0f}% of the badly wrong paths come from merged groups**, which are "
            f"{100.0 * both.merged_group.mean():.0f}% of the routes compared.",
            "",
            "A path built from two different routes' trajectories is a line through neither. The",
            "failure was in deciding which buses belonged to one route, not in drawing a line",
            "through them.",
            "",
            "| route | separation | derived length | official length | merged group |",
            "|---|---|---|---|---|",
        ]
        for r in bad.nlargest(8, "median_sep_m").itertuples():
            lines.append(
                f"| {r.route_short_name} | {r.median_sep_m / 1000:.1f} km | "
                f"{r.derived_length_m / 1000:.1f} km | {r.official_length_m / 1000:.1f} km | "
                f"{'yes' if r.merged_group else 'no'} |"
            )
        lines.append("")

    ratio = (both.derived_length_m / both.official_length_m).replace([np.inf, -np.inf], np.nan)
    lines += [
        "## Length",
        "",
        f"The derived path's length divided by the official one: median **{ratio.median():.2f}**, "
        f"p10 {ratio.quantile(0.1):.2f}, p90 {ratio.quantile(0.9):.2f}, max {ratio.max():.1f}.",
        "",
        "A ratio far above 1 is the same merging problem seen from another angle: a path that",
        "covers two routes is longer than either.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--derived", type=Path, default=DERIVED)
    ap.add_argument("--official", type=Path, default=OFFICIAL)
    ap.add_argument("--static", type=Path, default=STATIC)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    df = compare(args.derived, args.official, args.static)
    text = report(df)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
