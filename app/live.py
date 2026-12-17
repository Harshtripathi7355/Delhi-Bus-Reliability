"""Reading the live state for the map.

The streaming job upserts one row per bus into Postgres (`stream/live_state.py`). This reads it
back and works out which of those buses are bunched, which is the one thing a map can show that a
report card cannot: not "this route is uneven on average" but "those two buses are nose to tail
right now".

Kept separate from the Streamlit page so it can be tested without starting the app, and so a
Postgres that is down degrades to a message rather than a stack trace.
"""

from __future__ import annotations

import os

import numpy as np
import pandas as pd

# The app runs on the host, where compose publishes Postgres on 5433; the Spark container reaches
# it as postgres:5432 and sets LIVE_STATE_DSN itself.
DEFAULT_DSN = "postgresql://dilli:dilli@localhost:5433/dilli_bus_pulse"

MAX_AGE_S = 300  # a bus not heard from in 5 minutes is not "live"
BUNCHED_M = 250.0  # two buses this close on the same route are bunched

QUERY = """
SELECT vehicle_id, label, trip_id, route_id,
       lat, lon, bearing, vehicle_ts, feed_ts, last_seen, step_m, step_s,
       extract(epoch FROM now() - last_seen) AS age_s
FROM live_vehicle_state
WHERE last_seen > now() - make_interval(secs => %s)
"""

COLUMNS = [
    "vehicle_id", "label", "trip_id", "route_id",
    "lat", "lon", "bearing", "vehicle_ts", "feed_ts", "last_seen", "step_m", "step_s", "age_s",
]

MOVING_KMPH = 2.0  # below this a bus is standing, not running (docs/data_profile.md section 4)


def dsn() -> str:
    return os.environ.get("LIVE_STATE_DSN_APP") or os.environ.get("LIVE_STATE_DSN") or DEFAULT_DSN


class LiveStateUnavailable(RuntimeError):
    """Postgres is not reachable, or the live table is not there yet."""


def fetch(connection_string: str | None = None, max_age_s: int = MAX_AGE_S) -> pd.DataFrame:
    """Buses heard from in the last `max_age_s` seconds."""
    import psycopg

    try:
        with psycopg.connect(connection_string or dsn(), connect_timeout=5) as conn:  # noqa: SIM117
            with conn.cursor() as cur:
                cur.execute(QUERY, (max_age_s,))
                rows = cur.fetchall()
    except psycopg.Error as exc:
        raise LiveStateUnavailable(str(exc).strip().splitlines()[0]) from exc
    return pd.DataFrame(rows, columns=COLUMNS)


def moving(df: pd.DataFrame, min_kmph: float = MOVING_KMPH) -> pd.DataFrame:
    """Only the buses that are actually going somewhere.

    A parked bus keeps transmitting -- at 02:00 IST nine in ten vehicles in the feed moved under
    500 m in the hour -- and a yard full of them on one route reads as bunching. Speed comes from
    the step between this bus's last two fixes, never from the feed's own field.
    """
    if df.empty:
        return df
    kmph = 3.6 * df["step_m"] / df["step_s"].replace({0: None})
    return df[kmph.fillna(0) >= min_kmph].copy()


def mark_bunched(df: pd.DataFrame, radius_m: float = BUNCHED_M) -> pd.DataFrame:
    """Add `bunched`: is another bus on the same route within `radius_m`?

    Grouped by the feed's `route_id`, which is already one direction of one route. An earlier
    version grouped by an arithmetic (route_pair, direction) split, which merged unrelated routes
    and so called buses on *different* roads bunched -- see docs/route_identity.md.

    Pairwise within each group. The groups are small -- the busiest route in the feed runs about
    30 buses -- so the full distance matrix per group is cheaper than an index, and exact rather
    than approximate.
    """
    out = df.copy()
    out["bunched"] = False
    if out.empty:
        return out
    known = out["route_id"].notna() & (out["route_id"].astype(str) != "")
    for _key, g in out[known].groupby("route_id", sort=False):
        if len(g) < 2:
            continue
        lat = g["lat"].to_numpy(dtype=float)
        lon = g["lon"].to_numpy(dtype=float)
        # Equirectangular approximation: at Delhi's latitude and a 250 m radius the error is
        # centimetres, and it avoids a projection round-trip for every refresh of the map.
        mlat = np.radians(lat.mean())
        x = np.radians(lon) * np.cos(mlat) * 6_371_000
        y = np.radians(lat) * 6_371_000
        d2 = (x[:, None] - x[None, :]) ** 2 + (y[:, None] - y[None, :]) ** 2
        np.fill_diagonal(d2, np.inf)
        out.loc[g.index, "bunched"] = d2.min(axis=1) <= radius_m**2
    return out


def summary(df: pd.DataFrame) -> dict[str, object]:
    """The numbers above the map."""
    if df.empty:
        return {"buses": 0, "routes": 0, "bunched": 0, "bunched_pct": 0.0, "oldest_age_s": None}
    bunched = int(df.get("bunched", pd.Series(dtype=bool)).sum())
    return {
        "buses": len(df),
        "routes": int(df["route_id"].nunique()),
        "bunched": bunched,
        "bunched_pct": round(100.0 * bunched / len(df), 1),
        "oldest_age_s": int(df["age_s"].max()),
    }
