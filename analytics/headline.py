"""The headline reliability table, regenerated from the warehouse.

Every number in section 2 of `docs/findings.md` used to be produced by a query typed into a
terminal and then copied into the document by hand. That is fine once and a liability afterwards:
on the next rebuild nobody can tell whether a figure moved because the data moved or because the
aggregation was done differently. This module is the query, committed.

The one choice worth stating, because it is not the obvious one: a band's AWT and typical gap are
the **unweighted mean across (route, direction, day) cells**, not a mean weighted by how many
headways each cell carries. Weighting by headways answers "what does the average *wait* look like",
which the busiest handful of routes then dominates; the unweighted mean answers "what does the
average *route* look like", which is the question the report card asks. The two disagree by enough
to matter -- weighted, the evening peak reads 2.20x against the unweighted 1.96x -- so the choice
has to be deliberate and written down rather than rediscovered.

Unevenness is `2 * AWT / typical gap`. A passenger arriving at random at an evenly spaced route
waits half the headway, so an even route scores 1.0 and everything above it is unevenness alone,
measured against the route's own observed service rather than against a timetable.

    python -m analytics.headline --out docs/headline.md
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

import duckdb
import pandas as pd

log = logging.getLogger("headline")

WAREHOUSE = Path("data/warehouse.duckdb")
OUT = Path("docs/headline.md")

BAND_ORDER = ["early", "am_peak", "midday", "pm_peak", "night"]
BAND_LABEL = {
    "early": "Early (04-07)",
    "am_peak": "Morning peak (07-11)",
    "midday": "Midday (11-16)",
    "pm_peak": "Evening peak (16-21)",
    "night": "Night (21-04)",
}

# How many hours each band spans, so a band-day can be checked for being whole. A band observed
# for one hour of its five cannot be averaged in beside a band observed for all five: a one-hour
# window physically cannot contain a long gap followed by another bus, so a truncated band reports
# waits that are short for a reason that has nothing to do with the service. On this warehouse that
# was not hypothetical -- the five shortest evening-peak waits all came from 2026-12-21, whose
# evening peak is a 19:57-21:00 sliver, and they displaced the real ones.
BAND_HOURS = {"early": 3, "am_peak": 4, "midday": 5, "pm_peak": 5, "night": 7}

COMPLETE_BAND_DAYS_SQL = """
create or replace temp view complete_band_days as
with covered as (
  select service_date, time_band, count(distinct hour(crossing_ist)) as hrs
  from stg_crossings
  group by 1, 2
),
needed(time_band, need) as (values {needed})
select c.service_date, c.time_band
from covered c join needed n using (time_band)
where c.hrs >= n.need
"""

BANDS_SQL = """
select
  time_band,
  count(distinct route_id) as directions,
  sum(headways) as headways,
  avg(awt_min) as awt_min,
  avg(typical_headway_min) as typical_min,
  avg(bunching_pct) as bunching_pct,
  avg(gap_pct) as gap_pct
from mart_route_reliability
join complete_band_days using (service_date, time_band)
group by 1
"""

OVERALL_SQL = """
select
  count(distinct route_id) as directions,
  count(distinct route_key) as buses,
  count(distinct service_date) as days,
  sum(headways) as headways,
  avg(awt_min) as awt_min,
  avg(typical_headway_min) as typical_min
from mart_route_reliability
join complete_band_days using (service_date, time_band)
"""

STOPS_SQL = """
select
  count(*) as cells,
  count(distinct stop_id) as stops_scored,
  count(distinct stop_name) as stop_names,
  sum(case when awt_min > mean_headway_min then 1 else 0 end) as above_gap
from mart_point_wait
join complete_band_days using (service_date, time_band)
"""


def unevenness(awt: float, typical: float) -> float:
    """Waits as a multiple of what an evenly spaced route of the same frequency would give."""
    return 2.0 * awt / typical


def prepare(con: duckdb.DuckDBPyConnection) -> None:
    """Define `complete_band_days`. Idempotent, and every query here depends on it."""
    needed = ", ".join(f"('{b}', {h})" for b, h in BAND_HOURS.items())
    con.execute(COMPLETE_BAND_DAYS_SQL.format(needed=needed))


def bands(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    prepare(con)
    df = con.execute(BANDS_SQL).df()
    df["unevenness"] = unevenness(df["awt_min"], df["typical_min"])
    df["order"] = df["time_band"].map({b: i for i, b in enumerate(BAND_ORDER)})
    return df.sort_values("order").drop(columns="order").reset_index(drop=True)


def band_table(df: pd.DataFrame) -> str:
    head = (
        "| time band | route directions | headways | AWT | typical gap | **unevenness** "
        "| bunched | gaps |\n|---|---|---|---|---|---|---|---|"
    )
    rows = [
        f"| {BAND_LABEL.get(r.time_band, r.time_band)} | {int(r.directions):,} "
        f"| {int(r.headways):,} | {r.awt_min:.1f} min | {r.typical_min:.1f} min "
        f"| **{r.unevenness:.2f}x** | {r.bunching_pct:.1f}% | {r.gap_pct:.1f}% |"
        for r in df.itertuples()
    ]
    return "\n".join([head, *rows])


DROPPED_SQL = """
select
  (select count(*) from (select distinct service_date, time_band from mart_route_reliability))
    as all_band_days,
  (select count(*) from complete_band_days) as whole_band_days
"""


def report(con: duckdb.DuckDBPyConnection) -> str:
    prepare(con)
    d = con.execute(DROPPED_SQL).df().iloc[0]
    df = bands(con)
    o = con.execute(OVERALL_SQL).df().iloc[0]
    s = con.execute(STOPS_SQL).df().iloc[0]
    overall = unevenness(o.awt_min, o.typical_min)
    above_pct = 100.0 * s.above_gap / s.cells
    worst = df.loc[df["unevenness"].idxmax()]
    best = df.loc[df["unevenness"].idxmin()]
    whole, all_bd = int(d.whole_band_days), int(d.all_band_days)
    return f"""# The headline reliability table

Generated by `python -m analytics.headline`. The figures in section 2 of
[findings.md](findings.md) come from here; if the two disagree, this file is right and the
document is stale.

A band's AWT and typical gap are the mean across (route, direction, day) cells, each route
counting once however busy it is. A "route direction" is one `route_id`, which in this feed
already means one direction of one bus number -- `102UP` and `102DOWN` are separate ids. A "bus
number" is the `route_key` they share. Unevenness is `2 x AWT / typical gap`: an evenly spaced route
scores 1.00 whatever its frequency, so everything above that is unevenness and nothing in it is
the timetable's fault.

Only whole band-days count: a (day, band) is included when the recording covers every hour of that
band. {whole:,} of {all_bd:,} band-days qualify. The rest are the edges of the recording, and
including them would report a one-hour sliver of an evening peak as the whole evening.

## Overall

| measure | value |
|---|---|
| service days | {int(o.days)} |
| route directions | {int(o.directions):,} |
| bus numbers | {int(o.buses):,} |
| headways measured | {int(o.headways):,} |
| mean AWT | {o.awt_min:.2f} min |
| mean typical gap | {o.typical_min:.2f} min |
| **unevenness** | **{overall:.2f}x** |
| stops scored | {int(s.stops_scored):,} |
| ... under {int(s.stop_names):,} distinct names | two directions of a road usually share one name |
| (stop, band, day) cells | {int(s.cells):,} |
| cells whose AWT exceeds their own mean gap | {int(s.above_gap):,} ({above_pct:.1f}%) |

## By time band

{band_table(df)}

Evenest band: **{BAND_LABEL.get(best.time_band, best.time_band)}** at {best.unevenness:.2f}x.
Most uneven: **{BAND_LABEL.get(worst.time_band, worst.time_band)}** at {worst.unevenness:.2f}x.

## What this table cannot tell you

- It is a mean over every day in the warehouse, so a band seen on one day and a band seen on
  three are presented identically. [repeatability.md](repeatability.md) is the check on that.
- Unevenness is measured against each route's own observed typical gap. A route that is
  scheduled badly but run evenly scores 1.00 here.
- Stop-level figures are thinner than route-level ones: see the note in findings.md.
"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--warehouse", type=Path, default=WAREHOUSE)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if not args.warehouse.exists():
        log.error("no warehouse at %s -- run scripts/run_dbt.ps1 build first", args.warehouse)
        return 1
    con = duckdb.connect(str(args.warehouse), read_only=True)
    try:
        text = report(con)
    finally:
        con.close()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    log.info("wrote %s", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
