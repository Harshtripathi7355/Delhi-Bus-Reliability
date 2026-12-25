"""Does a route's reliability repeat, or is it a different route every day?

Every number this project publishes is an average over whatever happened to be recorded. That is
only worth reading if a route's behaviour is a property of the route. If the same route in the same
time band swings wildly from one day to the next, then "route 764DOWN waits 9 minutes" is a fact
about one evening, not about the route, and the report card is theatre.

Until 2026-12-17 the question could not be asked: no route had been observed twice in the same time
band. This module asks it the only honest way -- by splitting the record by service date and
comparing a route with itself.

Three things are reported:

1. **Coverage.** How many (route, band) cells have two or more days at all. Everything below rests
   on this number, and it is small.
2. **Spread.** For each cell seen on several days, the day-to-day variation in Average Wait Time,
   as a share of its own mean. A cell that reads 9 min one day and 27 the next is not a measurement.
3. **Rank stability.** Across day pairs, the Spearman correlation of route AWT. This is the
   question a reader actually has: if a route was among the worst yesterday, is it among the worst
   today? Rank stability can be high even when the absolute numbers move, and that is the useful
   case -- it means the league table is meaningful even if the minutes are not exact.

A comparison needs at least MIN_HEADWAYS headways on *each* day, otherwise the "variation" measured
is sampling noise in a thin cell rather than real day-to-day difference.

    python -m analytics.repeatability --out docs/repeatability.md
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

log = logging.getLogger("repeatability")

WAREHOUSE = Path("data/warehouse.duckdb")
OUT = Path("docs/repeatability.md")

# Per day, per cell. Below this the day's own AWT is too noisy to compare with another day's.
# Band lengths in hours, for the whole-band-day filter; see analytics.headline.
BAND_HOURS = {"early": 3, "am_peak": 4, "midday": 5, "pm_peak": 5, "night": 7}

MIN_HEADWAYS = 50
# "Most stable" is picked by smallest spread, and a spread can only be small by luck when there
# are few days to disagree: with thousands of cells, the very smallest spreads all belong to
# two-day cells whose two figures coincided, not to routes that are actually dependable. A cell
# seen on many days cannot coincide that precisely. So the stable table is restricted to cells
# with at least this many days. The unstable table needs no such guard: a large spread takes real
# variation to produce, so thinness biases that table towards the middle, not towards its top.
MIN_DAYS_FOR_STABLE = 5
# A route pair needs this many shared routes before a correlation between two days means anything.
MIN_ROUTES_FOR_CORRELATION = 15

BAND_ORDER = ["early", "am_peak", "midday", "pm_peak", "night"]
BAND_LABEL = {
    "early": "Early (04-07)",
    "am_peak": "Morning peak (07-11)",
    "midday": "Midday (11-16)",
    "pm_peak": "Evening peak (16-21)",
    "night": "Night (21-04)",
}


def connect(warehouse: Path = WAREHOUSE) -> duckdb.DuckDBPyConnection:
    if not warehouse.exists():
        raise FileNotFoundError(f"{warehouse} is missing. Run scripts/run_dbt.ps1 build first.")
    con = duckdb.connect()
    con.execute(f"attach '{warehouse.as_posix()}' as w (read_only)")
    return con


def cells(con: duckdb.DuckDBPyConnection, min_headways: int = MIN_HEADWAYS) -> pd.DataFrame:
    """One row per route, band and service date, for cells thick enough to compare.

    Restricted to band-days the recording covers in full, for the same reason as
    `analytics.headline`: a band seen for one hour of its five reports a short wait because the
    window is too narrow to hold a long gap, not because the buses came. Comparing that against a
    whole day of the same band would measure the recording, not the service.
    """
    needed = ", ".join(f"('{b}', {h})" for b, h in BAND_HOURS.items())
    con.execute(f"""
        create or replace temp view complete_band_days as
        with covered as (
          select service_date, time_band, count(distinct hour(crossing_ist)) as hrs
          from w.main.stg_crossings
          group by 1, 2
        ),
        needed(time_band, need) as (values {needed})
        select c.service_date, c.time_band
        from covered c join needed n using (time_band)
        where c.hrs >= n.need
    """)
    return con.execute(
        """
        select strftime(r.service_date, '%Y-%m-%d') as service_date,
               r.route_id, r.route_short_name, r.time_band, r.awt_min,
               r.typical_headway_min, r.bunching_pct, r.headways
        from w.main.mart_route_reliability r
        join complete_band_days c using (service_date, time_band)
        where r.headways >= ?
        order by r.route_id, r.time_band, r.service_date
        """,
        [min_headways],
    ).df()


def coverage(df: pd.DataFrame) -> pd.DataFrame:
    """How many days each (route, band) cell was seen on."""
    per_cell = df.groupby(["route_id", "time_band"], as_index=False)["service_date"].nunique()
    per_cell = per_cell.rename(columns={"service_date": "days"})
    out = (
        per_cell.groupby(["time_band", "days"], as_index=False)
        .size()
        .rename(columns={"size": "cells"})
    )
    out["band_order"] = out["time_band"].map({b: i for i, b in enumerate(BAND_ORDER)})
    return out.sort_values(["band_order", "days"]).drop(columns="band_order")


def spread(df: pd.DataFrame) -> pd.DataFrame:
    """Day-to-day variation in AWT within each repeated cell.

    Reported as the spread relative to the cell's own mean, so a 40-minute route and a 6-minute
    route are comparable. The range matters more than the standard deviation here: with two or
    three days there is no distribution to speak of, only a gap between the readings.
    """
    repeated = df.groupby(["route_id", "time_band"]).filter(
        lambda g: g["service_date"].nunique() >= 2
    )
    if repeated.empty:
        return repeated.assign(rel_range=[], mean_awt=[])
    grouped = repeated.groupby(["route_id", "route_short_name", "time_band"], as_index=False).agg(
        days=("service_date", "nunique"),
        mean_awt=("awt_min", "mean"),
        min_awt=("awt_min", "min"),
        max_awt=("awt_min", "max"),
        headways=("headways", "sum"),
    )
    grouped["rel_range"] = np.where(
        grouped["mean_awt"] > 0,
        100.0 * (grouped["max_awt"] - grouped["min_awt"]) / grouped["mean_awt"],
        np.nan,
    )
    return grouped.sort_values("rel_range", ascending=False)


def _spearman(a: pd.Series, b: pd.Series) -> float:
    """Spearman is Pearson on ranks, which is all it is here.

    pandas delegates `method="spearman"` to scipy, and scipy is not worth adding to this project
    for one correlation on a 16 GB laptop. Ties get their average rank, as Spearman requires.
    """
    return float(a.rank().corr(b.rank()))


def rank_stability(df: pd.DataFrame, min_routes: int = MIN_ROUTES_FOR_CORRELATION) -> pd.DataFrame:
    """Spearman correlation of route AWT between each pair of days, within a band.

    Spearman, not Pearson: the question is whether the *order* holds, and AWT has a long right
    tail that would let a handful of very bad routes carry a Pearson correlation on its own.
    """
    rows = []
    for band, g in df.groupby("time_band"):
        wide = g.pivot_table(index="route_id", columns="service_date", values="awt_min")
        dates = list(wide.columns)
        for i, a in enumerate(dates):
            for b in dates[i + 1 :]:
                both = wide[[a, b]].dropna()
                if len(both) < min_routes:
                    continue
                rows.append({
                    "time_band": band,
                    "day_a": a,
                    "day_b": b,
                    "routes": len(both),
                    "spearman": round(_spearman(both[a], both[b]), 3),
                })
    return pd.DataFrame(rows)


def report(cov: pd.DataFrame, spr: pd.DataFrame, ranks: pd.DataFrame, min_headways: int) -> str:
    lines: list[str] = [
        "# Does a route's reliability repeat?",
        "",
        "Generated by `python -m analytics.repeatability`. Every figure here is a check on whether",
        "the rest of the project's numbers describe a route or describe a day.",
        "",
        f"A route's day counts only if it carries at least **{min_headways} headways** in that",
        "band on that day; below that the day's own figure is sampling noise, and comparing two",
        "of them measures nothing.",
        "",
        "## 1. How much can be compared at all",
        "",
    ]

    repeated_cells = int(cov[cov["days"] >= 2]["cells"].sum()) if not cov.empty else 0
    total_cells = int(cov["cells"].sum()) if not cov.empty else 0
    if total_cells == 0:
        lines += ["No cell clears the threshold. Nothing below can be computed.", ""]
        return "\n".join(lines)

    lines += [
        f"Of **{total_cells:,}** (route, band) cells thick enough to use, "
        f"**{repeated_cells:,}** were seen on more than one day "
        f"({100.0 * repeated_cells / total_cells:.1f}%).",
        "",
        "| time band | days seen | cells |",
        "|---|---|---|",
    ]
    for r in cov.itertuples():
        lines.append(f"| {BAND_LABEL.get(r.time_band, r.time_band)} | {r.days} | {r.cells:,} |")
    lines.append("")

    if repeated_cells == 0:
        lines += [
            "**No route has been seen twice in the same time band.** Nothing in this project can",
            "yet be called a route's normal behaviour. Keep recording; this is the only fix.",
            "",
        ]
        return "\n".join(lines)

    lines += ["## 2. How far a route moves between days", ""]
    valid = spr.dropna(subset=["rel_range"])
    if valid.empty:
        lines += ["No repeated cell has a usable mean wait.", ""]
    else:
        lines += [
            "Range between a cell's best and worst day, as a share of its own mean wait:",
            "",
            "| percentile | spread |",
            "|---|---|",
        ]
        for q in (0.25, 0.5, 0.75, 0.9):
            lines.append(f"| p{int(q * 100)} | {valid['rel_range'].quantile(q):.0f}% |")
        lines += [
            "",
            f"Median **{valid['rel_range'].median():.0f}%**, over {len(valid):,} repeated cells.",
            "",
            "In plain terms: the typical route's wait moves by about "
            f"{valid['rel_range'].median():.0f}% of itself between one day and the next. A route "
            "reported at 20 minutes might be "
            f"{20 * (1 - valid['rel_range'].median() / 200):.0f}–"
            f"{20 * (1 + valid['rel_range'].median() / 200):.0f} minutes on any given day.",
            "",
            "**Least stable routes** — these are the ones whose published figure means least:",
            "",
            "| route | band | days | mean wait | best day | worst day | spread |",
            "|---|---|---|---|---|---|---|",
        ]
        for r in valid.head(8).itertuples():
            lines.append(
                f"| {r.route_short_name} | {BAND_LABEL.get(r.time_band, r.time_band)} | {r.days} "
                f"| {r.mean_awt:.1f} min | {r.min_awt:.1f} | {r.max_awt:.1f} | {r.rel_range:.0f}% |"
            )
        steady = valid[valid["days"] >= MIN_DAYS_FOR_STABLE]
        lines += [
            "",
            f"**Most stable routes** — a figure for these can be quoted. Restricted to cells seen "
            f"on at least {MIN_DAYS_FOR_STABLE} days: among two-day cells the smallest spreads are "
            f"coincidences, not dependability.",
            "",
        ]
        if steady.empty:
            lines += [
                f"No cell was seen on {MIN_DAYS_FOR_STABLE} or more days, so there is nothing "
                "here that a figure could honestly be quoted for.",
                "",
            ]
        else:
            lines += [
                "| route | band | days | mean wait | best day | worst day | spread |",
                "|---|---|---|---|---|---|---|",
            ]
            for r in steady.tail(8).iloc[::-1].itertuples():
                lines.append(
                    f"| {r.route_short_name} | {BAND_LABEL.get(r.time_band, r.time_band)} "
                    f"| {r.days} | {r.mean_awt:.1f} min | {r.min_awt:.1f} | {r.max_awt:.1f} "
                    f"| {r.rel_range:.0f}% |"
                )
            lines.append("")

    lines += ["## 3. Does the league table hold from day to day?", ""]
    if ranks.empty:
        lines += [
            "No pair of days shares enough routes in one band to correlate. This is the question",
            "that matters most for the report card, and it is still unanswerable.",
            "",
        ]
    else:
        lines += [
            "Spearman correlation of route wait between two days, within one time band. 1.0 would",
            "mean the ranking is identical; 0 would mean yesterday's ranking tells you nothing.",
            "",
            "| time band | day A | day B | routes | Spearman |",
            "|---|---|---|---|---|",
        ]
        for r in ranks.itertuples():
            lines.append(
                f"| {BAND_LABEL.get(r.time_band, r.time_band)} | {r.day_a} | {r.day_b} "
                f"| {r.routes} | **{r.spearman}** |"
            )
        best = ranks["spearman"].max()
        lines += [
            "",
            f"Strongest agreement between two days: **{best}**.",
            "",
        ]
        if best >= 0.6:
            lines.append(
                "The ranking largely holds. A route that waits badly on one day tends to wait "
                "badly on another, so the report card's ordering is reporting a property of the "
                "route even where the exact minutes move."
            )
        elif best >= 0.3:
            lines.append(
                "The ranking partly holds: there is real signal, but a route's position moves "
                "enough that only the extremes should be read as the route's own behaviour."
            )
        else:
            lines.append(
                "**The ranking does not hold.** On this evidence the report card's ordering is "
                "mostly which day was recorded, not which route is worse. Do not publish a "
                "league table on this basis."
            )
        lines.append("")

    lines += [
        "## What this does not settle",
        "",
        "- Consecutive days in one week, in one December, with no public holiday or protest in the",
        "  record. Seasonal and weekly effects are entirely unmeasured.",
        "- A band is four or five hours wide. Two days can agree at this resolution while",
        "  disagreeing about any particular hour.",
        "- Cells below the headway threshold are excluded, and those are the thin, infrequent",
        "  routes — which are also the ones most likely to be unstable. This measurement is",
        "  biased toward the routes that behave.",
        "",
    ]
    return "\n".join(lines)


def build(warehouse: Path = WAREHOUSE, min_headways: int = MIN_HEADWAYS) -> str:
    con = connect(warehouse)
    try:
        df = cells(con, min_headways)
    finally:
        con.close()
    log.info("cells above the threshold: %s", f"{len(df):,}")
    return report(coverage(df), spread(df), rank_stability(df), min_headways)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--warehouse", type=Path, default=WAREHOUSE)
    ap.add_argument("--min-headways", type=int, default=MIN_HEADWAYS)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    text = build(args.warehouse, args.min_headways)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
