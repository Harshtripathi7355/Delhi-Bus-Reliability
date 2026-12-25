"""Which (service date, time band) pairs the recording actually covers in full.

Every figure this project publishes is a mean over band-days, and a band-day is only comparable
with another if the recording spans the whole band. A band recorded for one hour of its five
cannot hold a long gap followed by another bus, so it reports a short wait for a reason that has
nothing to do with the service. That is not a hypothetical: before this filter existed, the five
shortest evening-peak waits in `findings.md` all came from 2026-12-21, whose evening peak is a
19:57-21:00 sliver, and they had pushed the five genuine ones off the table.

This lives in its own module because three separate consumers need the same answer -- the headline
table, the repeatability check and the app -- and when the app alone lacked it, it advertised
7,480,153 headways on its front page against the documents' 7,013,253. One definition, imported.
"""

from __future__ import annotations

import duckdb

# How many distinct clock hours each band spans.
BAND_HOURS = {"early": 3, "am_peak": 4, "midday": 5, "pm_peak": 5, "night": 7}

SQL = """
create or replace temp view complete_band_days as
with covered as (
  select service_date, time_band, count(distinct hour(crossing_ist)) as hrs
  from {crossings}
  group by 1, 2
),
needed(time_band, need) as (values {needed})
select c.service_date, c.time_band
from covered c join needed n using (time_band)
where c.hrs >= n.need
"""


def prepare(con: duckdb.DuckDBPyConnection, crossings: str = "stg_crossings") -> None:
    """Define the `complete_band_days` view on `con`. Idempotent.

    `crossings` lets a caller point at a qualified name such as `w.main.stg_crossings` when the
    warehouse is attached rather than opened directly.
    """
    needed = ", ".join(f"('{band}', {hours})" for band, hours in BAND_HOURS.items())
    con.execute(SQL.format(crossings=crossings, needed=needed))
