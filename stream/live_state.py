"""Live state: the latest known position of every bus, in Postgres.

Sink 2 of the streaming job (the plan's Phase 2). The silver Parquet answers "what happened"; this
answers "where is every bus right now", which a map needs as a point lookup rather than a scan.

Two things make it safe to run beside a stream that can replay:

* **the upsert refuses to go backwards.** A batch being retried, or an out-of-order partition,
  must not move a bus to an older position. `ON CONFLICT` only writes when the incoming
  `vehicle_ts` is newer, so replaying an old batch is a no-op rather than a corruption.
* **only the newest fix per bus is sent.** A micro-batch holds many fixes for a bus; writing all
  of them would be the same row updated N times. One row per bus per batch is a few thousand at
  Delhi's size, small enough to collect to the driver.

The per-minute route counts are appended, not upserted, with the same guard supplied by the
primary key: rerunning a batch rewrites the same minute with the same numbers.
"""

from __future__ import annotations

import logging
import os

import pandas as pd

log = logging.getLogger("live_state")

STATE_COLUMNS = [
    "vehicle_id", "label", "trip_id", "route_id", "route_pair", "direction",
    "lat", "lon", "bearing", "vehicle_ts", "feed_ts", "step_m", "step_s",
]

UPSERT_STATE = f"""
INSERT INTO live_vehicle_state ({", ".join(STATE_COLUMNS)}, last_seen)
VALUES ({", ".join(["%s"] * len(STATE_COLUMNS))}, now())
ON CONFLICT (vehicle_id) DO UPDATE SET
    {", ".join(f"{c} = excluded.{c}" for c in STATE_COLUMNS if c != "vehicle_id")},
    last_seen = now()
WHERE excluded.vehicle_ts > live_vehicle_state.vehicle_ts
"""

UPSERT_MINUTE = """
INSERT INTO live_route_minute (minute_ts, route_pair, direction, buses, avg_speed_kmph)
VALUES (%s, %s, %s, %s, %s)
ON CONFLICT (minute_ts, route_pair, direction) DO UPDATE SET
    buses = excluded.buses,
    avg_speed_kmph = excluded.avg_speed_kmph
"""


def dsn() -> str:
    """Connection string, from the environment the compose stack sets."""
    return os.environ.get(
        "LIVE_STATE_DSN",
        "postgresql://dilli:dilli@postgres:5432/dilli_bus_pulse",
    )


def route_pair(route_id: object) -> tuple[int | None, int | None]:
    """`(route_pair, direction)` from a feed route id, or `(None, None)` if it is not numeric.

    The same split the batch tier uses: the feed's `route_id` is a direction, and ids pair as
    (odd, odd+1). See docs/data_profile.md.
    """
    try:
        r = int(str(route_id))
    except (TypeError, ValueError):
        return None, None
    return (r + 1) // 2, r % 2


def latest_per_vehicle(pdf: pd.DataFrame) -> pd.DataFrame:
    """One row per bus: its newest fix in this batch, with route_pair and direction filled in."""
    if pdf.empty:
        return pdf.reindex(columns=STATE_COLUMNS)
    newest = (
        pdf.sort_values("vehicle_ts")
        .drop_duplicates("vehicle_id", keep="last")
        .reset_index(drop=True)
    )
    pairs = newest["route_id"].map(route_pair)
    newest = newest.assign(
        route_pair=[p[0] for p in pairs],
        direction=[p[1] for p in pairs],
    )
    for col in STATE_COLUMNS:
        if col not in newest.columns:
            newest[col] = None
    return newest[STATE_COLUMNS]


def route_minutes(pdf: pd.DataFrame) -> pd.DataFrame:
    """Buses seen and their average ground speed, per route direction per minute."""
    cols = ["minute_ts", "route_pair", "direction", "buses", "avg_speed_kmph"]
    if pdf.empty:
        return pdf.reindex(columns=cols)
    df = pdf.copy()
    pairs = df["route_id"].map(route_pair)
    df["route_pair"] = [p[0] for p in pairs]
    df["direction"] = [p[1] for p in pairs]
    df = df[df["route_pair"].notna()]
    if df.empty:
        return df.reindex(columns=cols)
    df["minute_ts"] = pd.to_datetime(df["vehicle_ts"], unit="s", utc=True).dt.floor("min")
    # Speed from positions, never from the feed's own field, which runs backwards.
    df["kmph"] = 3.6 * df["step_m"] / df["step_s"].replace({0: None})
    out = (
        df.groupby(["minute_ts", "route_pair", "direction"], as_index=False)
        .agg(buses=("vehicle_id", "nunique"), avg_speed_kmph=("kmph", "mean"))
    )
    out["route_pair"] = out["route_pair"].astype("int64")
    out["direction"] = out["direction"].astype("int64")
    return out[cols]


def _rows(df: pd.DataFrame) -> list[tuple]:
    """Plain Python tuples: psycopg will not take numpy scalars or pandas NA."""
    return [
        tuple(None if pd.isna(v) else (v.item() if hasattr(v, "item") else v) for v in row)
        for row in df.itertuples(index=False, name=None)
    ]


def write(conn, state: pd.DataFrame, minutes: pd.DataFrame) -> tuple[int, int]:
    """Upsert both tables in one transaction. Returns the row counts offered."""
    state_rows, minute_rows = _rows(state), _rows(minutes)
    with conn.cursor() as cur:
        if state_rows:
            cur.executemany(UPSERT_STATE, state_rows)
        if minute_rows:
            cur.executemany(UPSERT_MINUTE, minute_rows)
    conn.commit()
    return len(state_rows), len(minute_rows)


def make_sink(connection_string: str | None = None):
    """A `foreachBatch` sink writing live state, for `stream.process_positions`."""
    connection_string = connection_string or dsn()

    def sink(pdf: pd.DataFrame) -> None:
        import psycopg

        state = latest_per_vehicle(pdf)
        minutes = route_minutes(pdf)
        if state.empty and minutes.empty:
            return
        with psycopg.connect(connection_string, connect_timeout=10) as conn:
            n_state, n_minutes = write(conn, state, minutes)
        log.info("live state: %d vehicles, %d route-minutes", n_state, n_minutes)

    return sink
