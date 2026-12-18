"""A smoke test for `crossings.build()` against a tiny synthetic feed.

Every other test in this project exercises a pure function. That left the module entry points --
the code that actually produces every published number -- covered only by running them by hand,
and on 2026-12-18 that gap let a query reference a column its own table did not select: the unit
tests passed and `python -m analytics.validate_interpolation` died on the first route.

This builds a two-day feed for one straight route in a tmpdir and runs the real `build()` over it.
It is deliberately small enough to stay fast, and deliberately shaped so that the one thing most
likely to break -- a trip id reused on a second day -- is what it asserts.
"""

from __future__ import annotations

import datetime as dt

import duckdb
import numpy as np
import pandas as pd
import pytest
from pyproj import Transformer
from shapely import LineString

from analytics import crossings

TO_DEG = Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True)

ROUTE = "7"
TRIP = "7_22_47_001"
# A straight 2 km line east from a point in Delhi, in UTM 43N so the metres are real.
X0, Y0 = 722_000.0, 3_166_000.0
LENGTH_M = 2_000.0

# Two service dates, same trip id, different bus -- exactly the collision the real feed produced.
# The dates are real `date` objects, not strings: silver stores service_date as a hive partition
# that DuckDB reads back as DATE, and build() writes it out as date32. A string fixture would pass
# a shape the real pipeline never sees.
DAYS = [
    (dt.date(2026, 12, 14), "DL1PD8172", 1_797_000_000),
    (dt.date(2026, 12, 17), "DL1PE0260", 1_797_259_200),
]


def line_wkt() -> str:
    xs = np.array([X0, X0 + LENGTH_M])
    ys = np.array([Y0, Y0])
    lon, lat = TO_DEG.transform(xs, ys)
    return LineString(np.column_stack([lon, lat])).wkt


def silver_rows() -> pd.DataFrame:
    """A bus crawling the whole line once a day, a fix every 30 s."""
    rows = []
    for service_date, vehicle, t0 in DAYS:
        for i in range(21):
            x = X0 + LENGTH_M * i / 20.0
            lon, lat = TO_DEG.transform(x, Y0)
            rows.append(
                {
                    "service_date": service_date,
                    "route_id": ROUTE,
                    "trip_id": TRIP,
                    "vehicle_id": vehicle,
                    "vehicle_ts": float(t0 + 30 * i),
                    "lat": float(lat),
                    "lon": float(lon),
                    "reject_reason": None,
                }
            )
    return pd.DataFrame(rows)


@pytest.fixture
def feed(tmp_path):
    """Writes silver, shapes and stops to disk and hands back the paths build() wants."""
    silver = tmp_path / "silver"
    silver.mkdir()
    silver_rows().to_parquet(silver / "part.parquet", index=False)

    shapes = tmp_path / "route_shapes.parquet"
    pd.DataFrame(
        [
            {
                "route_id": ROUTE,
                "route_key": "7",
                "direction_id": 1,
                "route_short_name": "7UP",
                "confidence": "good",
                "wkt_wgs84": line_wkt(),
            }
        ]
    ).to_parquet(shapes, index=False)

    stops = tmp_path / "route_stops.parquet"
    pd.DataFrame(
        [
            {
                "route_id": ROUTE,
                "stop_id": f"s{i}",
                "stop_name": f"Stop {i}",
                "stop_sequence": i,
                "ref_point_m": float(m),
                "usable": True,
            }
            for i, m in enumerate([500.0, 1_000.0, 1_500.0], start=1)
        ]
    ).to_parquet(stops, index=False)

    return str(silver / "*.parquet"), str(shapes), str(stops)


def run(feed) -> pd.DataFrame:
    silver_glob, shapes, stops = feed
    con = duckdb.connect(":memory:")
    try:
        table = crossings.build(con, silver_glob, shapes, crossings.SPACING_M, stops)
    finally:
        con.close()
    return table.to_pandas()


class TestBuildSmoke:
    def test_it_produces_a_crossing_for_every_stop_on_every_day(self, feed):
        df = run(feed)
        assert len(df) == 6, df
        assert sorted(df["stop_id"].unique()) == ["s1", "s2", "s3"]
        assert sorted(df["service_date"].astype(str).unique()) == ["2026-12-14", "2026-12-17"]

    def test_the_two_days_are_not_spliced_into_one_trajectory(self, feed):
        """The regression this file exists for: one trip id, two days, two separate runs.

        Grouped on the trip id alone, the second day's fixes continue the first day's trajectory,
        and the crossings land under whichever date happened to come first.
        """
        df = run(feed)
        per_day = df.groupby(df["service_date"].astype(str))["stop_id"].count()
        assert per_day.to_dict() == {"2026-12-14": 3, "2026-12-17": 3}

    def test_each_day_keeps_its_own_bus(self, feed):
        df = run(feed)
        got = df.groupby(df["service_date"].astype(str))["vehicle_id"].unique()
        assert list(got["2026-12-14"]) == ["DL1PD8172"]
        assert list(got["2026-12-17"]) == ["DL1PE0260"]

    def test_the_crossing_times_are_interpolated_between_fixes(self, feed):
        # 2 km in 600 s at a steady crawl, so 500 m lands at t0 + 150 s.
        df = run(feed)
        first = df[(df["service_date"].astype(str) == "2026-12-14") & (df["stop_id"] == "s1")]
        assert float(first["crossing_ts"].iloc[0]) == pytest.approx(1_797_000_000 + 150, abs=1.0)

    def test_a_straight_route_has_no_ambiguous_stops(self, feed):
        df = run(feed)
        assert not df["ambiguous"].any()
