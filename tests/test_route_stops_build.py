"""A smoke test for `route_stops.build()` against a tiny synthetic static feed.

`route_stops` sits directly upstream of every published wait: crossings are measured at the stops
it places, so a route it drops is a route that disappears from the report card. Its unit tests
cover the geometry helpers; this covers the SQL that feeds them, which is where a schema change in
the static feed would land.

The fixture is one straight 2 km route with four stops on it, plus a short working of the same
route that calls at two, because picking the longest working is the behaviour most easily broken.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pyproj import Transformer
from shapely import LineString

from analytics import route_stops

TO_DEG = Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True)

ROUTE = "7"
SHAPE = "shp7"
X0, Y0 = 722_000.0, 3_166_000.0
LENGTH_M = 2_000.0
STOP_M = [0.0, 500.0, 1_200.0, 2_000.0]


def deg(x: float, y: float) -> tuple[float, float]:
    lon, lat = TO_DEG.transform(x, y)
    return float(lon), float(lat)


def line_wkt() -> str:
    pts = [deg(X0, Y0), deg(X0 + LENGTH_M, Y0)]
    return LineString(pts).wkt


@pytest.fixture
def static_feed(tmp_path: Path) -> tuple[Path, Path]:
    """dim_trips, dim_stops, fct_stop_times and route_shapes, as build() expects to find them."""
    static_dir = tmp_path / "static_parquet"
    static_dir.mkdir()

    # The full working calls at all four stops; the short one turns back after two. build() must
    # take its stop list from the longer of the two.
    pd.DataFrame(
        [
            {"trip_id": "full", "route_id": ROUTE, "service_id": "d", "shape_id": SHAPE,
             "trip_headsign": "7UP", "working": "full"},
            {"trip_id": "short", "route_id": ROUTE, "service_id": "d", "shape_id": SHAPE,
             "trip_headsign": "7UP", "working": "short"},
        ]
    ).to_parquet(static_dir / "dim_trips.parquet", index=False)

    stops = []
    for i, m in enumerate(STOP_M, start=1):
        lon, lat = deg(X0 + m, Y0)
        stops.append(
            {"stop_id": f"s{i}", "stop_code": f"S{i}", "stop_name": f"Stop {i}",
             "stop_lat": lat, "stop_lon": lon}
        )
    pd.DataFrame(stops).to_parquet(static_dir / "dim_stops.parquet", index=False)

    times = [
        {"trip_id": "full", "stop_id": f"s{i}", "stop_sequence": i,
         "arrival_s": 600 * i, "departure_s": 600 * i, "stop_dist": None}
        for i in range(1, 5)
    ] + [
        {"trip_id": "short", "stop_id": f"s{i}", "stop_sequence": i,
         "arrival_s": 600 * i, "departure_s": 600 * i, "stop_dist": None}
        for i in range(1, 3)
    ]
    pd.DataFrame(times).to_parquet(static_dir / "fct_stop_times.parquet", index=False)

    shapes = tmp_path / "route_shapes.parquet"
    pd.DataFrame(
        [
            {"route_id": ROUTE, "route_key": "7", "direction_id": 1, "route_short_name": "7UP",
             "shape_id": SHAPE, "confidence": "good", "wkt_wgs84": line_wkt()}
        ]
    ).to_parquet(shapes, index=False)

    return static_dir, shapes


def run(static_feed) -> pd.DataFrame:
    static_dir, shapes = static_feed
    return route_stops.build(static_dir, shapes).to_pandas()


class TestBuildSmoke:
    def test_every_stop_of_the_longest_working_is_placed(self, static_feed):
        df = run(static_feed)
        assert list(df["stop_id"]) == ["s1", "s2", "s3", "s4"]
        assert list(df["stop_name"]) == [f"Stop {i}" for i in range(1, 5)]

    def test_the_short_working_does_not_shorten_the_route(self, static_feed):
        """A route's trips do not all call at the same stops; the full working is the one to use."""
        assert len(run(static_feed)) == 4

    def test_the_stops_land_where_they_were_put(self, static_feed):
        df = run(static_feed).sort_values("stop_sequence")
        assert np.allclose(df["ref_point_m"].to_numpy(), STOP_M, atol=2.0)

    def test_stops_on_the_line_have_essentially_no_offset(self, static_feed):
        assert run(static_feed)["offset_m"].max() < 2.0

    def test_a_route_whose_stops_run_in_order_is_usable(self, static_feed):
        df = run(static_feed)
        assert bool(df["usable"].all())
        assert float(df["monotonic_pct"].iloc[0]) == pytest.approx(100.0)

    def test_a_route_without_a_good_path_is_skipped(self, static_feed, tmp_path):
        static_dir, shapes = static_feed
        bad = pd.read_parquet(shapes).assign(confidence="low")
        bad.to_parquet(shapes, index=False)
        assert run((static_dir, shapes)).empty

    def test_a_missing_static_file_says_what_to_run(self, static_feed):
        static_dir, shapes = static_feed
        (static_dir / "dim_stops.parquet").unlink()
        with pytest.raises(FileNotFoundError, match="static_gtfs"):
            route_stops.build(static_dir, shapes)
