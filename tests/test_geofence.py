"""The box that decides whether a fix is a bus or bad GPS.

A geofence is a destructive filter: a fix it rejects is gone from every number downstream, with no
error and nothing in a log. On 2026-12-18 its northern edge sat at 29.5, below the operator's own
northernmost stop at 29.691, and the consequence was invisible -- two real routes to Karnal lost a
third of their fixes as "bad GPS" while sitting a median 12.6 m from their own official shape, and
4 of each route's 13 stops silently never appeared in the report card.

The invariant worth pinning is therefore not a number but a relation: the box must contain
everywhere the operator says its buses stop.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from analytics.profile_rt import NCR_BBOX
from analytics.silver import NCR

STOPS = Path("data/static_parquet/dim_stops.parquet")

# The extent of the static feed's 6,862 stops as loaded on 2026-12-18, so this test says something
# even where the parquet is not on disk -- in CI, for instance.
STOP_EXTENT = {"lat_min": 28.192, "lat_max": 29.691, "lon_min": 76.601, "lon_max": 77.431}


class TestTheBoxCoversTheService:
    def test_it_contains_the_known_stop_extent(self):
        assert NCR["lat_min"] <= STOP_EXTENT["lat_min"]
        assert NCR["lat_max"] >= STOP_EXTENT["lat_max"]
        assert NCR["lon_min"] <= STOP_EXTENT["lon_min"]
        assert NCR["lon_max"] >= STOP_EXTENT["lon_max"]

    def test_karnal_is_inside_it(self):
        """The specific stop the old bound cut off, named so a future edit has to face it."""
        karnal_lat, karnal_lon = 29.691, 76.99
        assert NCR["lat_min"] <= karnal_lat <= NCR["lat_max"]
        assert NCR["lon_min"] <= karnal_lon <= NCR["lon_max"]

    def test_the_margin_is_not_absurd(self):
        """Generous is the point; unbounded is not. A box this size still excludes most of India."""
        assert NCR["lat_max"] - NCR["lat_min"] <= 3.0
        assert NCR["lon_max"] - NCR["lon_min"] <= 3.0

    @pytest.mark.skipif(not STOPS.exists(), reason="static GTFS not loaded")
    def test_no_loaded_stop_falls_outside_it(self):
        con = duckdb.connect(":memory:")
        try:
            outside = con.execute(
                f"""
                select count(*) from read_parquet('{STOPS.as_posix()}')
                where stop_lat not between {NCR["lat_min"]} and {NCR["lat_max"]}
                   or stop_lon not between {NCR["lon_min"]} and {NCR["lon_max"]}
                """
            ).fetchone()[0]
        finally:
            con.close()
        assert outside == 0


class TestOneBoxOnly:
    def test_the_profile_uses_the_pipeline_box(self):
        """Two copies drifted apart once; they are now the same object, and should stay so."""
        assert NCR_BBOX is NCR
