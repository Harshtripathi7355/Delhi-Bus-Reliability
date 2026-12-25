"""A smoke test for `route_shapes.build()` against a tiny synthetic feed.

`route_shapes` decides which routes have a usable path, and every later stage is restricted to
those routes: a route it marks bad is a route that never reaches the report card. Until this file
existed it was one of three entry points verified only by being run, and it cost a rebuild to find
out -- after a week of recording it died with a bare `GEOSException` on a geometry that was
perfectly valid, because it pulled every fix in the warehouse into NumPy first and ran the machine
out of memory. The sampling tests below are the regression test for that.

The fixture is one straight 10 km route with fixes strung along it, plus a route whose fixes sit a
kilometre off its own shape, because telling those two apart is the module's whole job.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pyproj import Transformer
from shapely import LineString

from analytics import route_shapes

TO_DEG = Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True)

GOOD, STRAY = "100", "200"
X0, Y0 = 722_000.0, 3_166_000.0
LENGTH_M = 10_000.0
N_FIXES = 900


def deg(x: float, y: float) -> tuple[float, float]:
    lon, lat = TO_DEG.transform(x, y)
    return float(lon), float(lat)


def line_wkt(y: float = Y0) -> str:
    return LineString([deg(X0, y), deg(X0 + LENGTH_M, y)]).wkt


@pytest.fixture
def feed(tmp_path: Path) -> tuple[Path, str]:
    """dim_routes, dim_trips, dim_shapes and a silver parquet, as build() expects them."""
    static_dir = tmp_path / "static_parquet"
    static_dir.mkdir()

    pd.DataFrame(
        [
            {"route_id": GOOD, "route_key": "100", "direction_id": 1,
             "route_short_name": "100UP"},
            {"route_id": STRAY, "route_key": "200", "direction_id": 1,
             "route_short_name": "200UP"},
        ]
    ).to_parquet(static_dir / "dim_routes.parquet", index=False)

    pd.DataFrame(
        [{"trip_id": f"t{i}", "route_id": r, "service_id": "d", "shape_id": f"shp{r}",
          "trip_headsign": f"{r}UP", "working": "full"}
         for r in (GOOD, STRAY) for i in range(3)]
    ).to_parquet(static_dir / "dim_trips.parquet", index=False)

    pd.DataFrame(
        [
            {"shape_id": f"shp{GOOD}", "wkt_wgs84": line_wkt()},
            {"shape_id": f"shp{STRAY}", "wkt_wgs84": line_wkt()},
        ]
    ).to_parquet(static_dir / "dim_shapes.parquet", index=False)

    rows = []
    # The good route's fixes walk its path from one end to the other, in time order.
    for i in range(N_FIXES):
        lon, lat = deg(X0 + LENGTH_M * i / (N_FIXES - 1), Y0)
        rows.append({"route_id": GOOD, "lon": lon, "lat": lat, "vehicle_ts": 1_797_000_000 + i})
    # The stray route's sit a kilometre north of the shape it is supposed to be running.
    for i in range(N_FIXES):
        lon, lat = deg(X0 + LENGTH_M * i / (N_FIXES - 1), Y0 + 1_000.0)
        rows.append({"route_id": STRAY, "lon": lon, "lat": lat, "vehicle_ts": 1_797_000_000 + i})

    silver = tmp_path / "silver"
    silver.mkdir()
    pd.DataFrame(rows).to_parquet(silver / "part.parquet", index=False)
    return static_dir, (silver / "*.parquet").as_posix()


def run(feed) -> pd.DataFrame:
    static_dir, glob = feed
    return route_shapes.build(static_dir, glob).to_pandas()


class TestBuildSmoke:
    def test_both_routes_are_judged(self, feed):
        df = run(feed)
        assert set(df["route_id"]) == {GOOD, STRAY}

    def test_a_route_running_its_own_shape_is_good(self, feed):
        row = run(feed).set_index("route_id").loc[GOOD]
        assert row["confidence"] == "good"
        assert row["median_fit_m"] < 5.0

    def test_a_route_a_kilometre_off_its_shape_is_not(self, feed):
        """The whole point of the module: an official path a bus does not follow is not evidence."""
        row = run(feed).set_index("route_id").loc[STRAY]
        assert row["confidence"] != "good"
        assert row["median_fit_m"] > 900.0

    def test_the_length_is_the_path_not_the_fixes(self, feed):
        row = run(feed).set_index("route_id").loc[GOOD]
        assert row["length_m"] == pytest.approx(LENGTH_M, abs=50.0)


class TestSampling:
    """Why these exist: see the module docstring. Holding every fix is what broke the rebuild."""

    def test_no_route_returns_more_fixes_than_the_cap(self, feed):
        static_dir, glob = feed
        con = route_shapes.duckdb.connect()
        route_shapes.register(con, static_dir, glob)
        got = route_shapes.observed_fixes(con, max_per_route=100)
        assert got, "the fixture should produce at least one route"
        for route, (lon, lat) in got.items():
            assert lon.size <= 100, f"{route} returned {lon.size} fixes against a cap of 100"
            assert lon.size == lat.size

    def test_the_sample_spans_the_route_rather_than_its_start(self, feed):
        """A stride, not a `limit`. The fixes are in time order along the path, so taking the
        first N of a route that runs west to east would describe only its western end -- and a
        route is judged on how far its fixes sit from the path along its whole length."""
        static_dir, glob = feed
        con = route_shapes.duckdb.connect()
        route_shapes.register(con, static_dir, glob)
        lon, _lat = route_shapes.observed_fixes(con, max_per_route=50)[GOOD]
        full_lon, _ = route_shapes.observed_fixes(con, max_per_route=N_FIXES * 10)[GOOD]
        span = (lon.max() - lon.min()) / (full_lon.max() - full_lon.min())
        assert span > 0.9, f"sample covers only {span:.0%} of the route's extent"

    def test_a_cap_above_the_data_keeps_every_fix(self, feed):
        static_dir, glob = feed
        con = route_shapes.duckdb.connect()
        route_shapes.register(con, static_dir, glob)
        got = route_shapes.observed_fixes(con, max_per_route=N_FIXES * 10)
        assert got[GOOD][0].size == N_FIXES

    def test_the_sample_is_evenly_spaced(self, feed):
        """An even stride keeps a route with one very busy stretch from dominating its own fit."""
        static_dir, glob = feed
        con = route_shapes.duckdb.connect()
        route_shapes.register(con, static_dir, glob)
        lon, _ = route_shapes.observed_fixes(con, max_per_route=90)[GOOD]
        steps = np.diff(np.sort(lon))
        assert steps.std() / steps.mean() < 0.05
