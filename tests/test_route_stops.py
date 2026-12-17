"""Placing the static feed's real stops along a route's official path."""

from __future__ import annotations

import numpy as np
import pytest
from shapely import LineString

from analytics import route_stops


def meridian(km: float = 10.0) -> LineString:
    """A straight north-south line through Delhi, in metres."""
    x, y = route_stops.TO_M.transform([77.2, 77.2], [28.6, 28.6 + km / 111.0])
    return LineString(np.column_stack([x, y]))


class TestMonotonicShare:
    def test_stops_in_order_agree_completely(self):
        assert route_stops.monotonic_share(np.array([0.0, 500.0, 1200.0])) == 100.0

    def test_one_stop_out_of_order_shows_up(self):
        # Three gaps, one of them backwards.
        share = route_stops.monotonic_share(np.array([0.0, 500.0, 300.0, 1200.0]))
        assert share == pytest.approx(100.0 * 2 / 3)

    def test_a_reversed_list_agrees_nowhere(self):
        assert route_stops.monotonic_share(np.array([1200.0, 500.0, 0.0])) == 0.0

    def test_a_single_stop_cannot_disagree(self):
        assert route_stops.monotonic_share(np.array([100.0])) == 100.0

    def test_no_stops_cannot_disagree(self):
        assert route_stops.monotonic_share(np.empty(0)) == 100.0

    def test_two_stops_at_the_same_place_do_not_count_as_forward(self):
        # A pair of stops projecting to one point is a sign the shape doubles back there.
        assert route_stops.monotonic_share(np.array([500.0, 500.0])) == 0.0


class TestProjectStops:
    def test_a_stop_on_the_line_lands_where_it_sits(self):
        line = meridian(10.0)
        # Half way up: 28.6 + 5/111 degrees.
        along, offset = route_stops.project_stops(
            line, np.array([77.2]), np.array([28.6 + 5.0 / 111.0])
        )
        assert along[0] == pytest.approx(line.length / 2, rel=0.01)
        assert offset[0] < 1.0

    def test_a_stop_beside_the_line_keeps_its_offset(self):
        line = meridian(10.0)
        # About 200 m east at this latitude.
        along, offset = route_stops.project_stops(
            line, np.array([77.2 + 0.00205]), np.array([28.6 + 5.0 / 111.0])
        )
        assert offset[0] == pytest.approx(200, rel=0.15)
        assert along[0] == pytest.approx(line.length / 2, rel=0.01)

    def test_stops_come_back_in_the_order_given_not_sorted(self):
        line = meridian(10.0)
        lats = np.array([28.6 + 8.0 / 111.0, 28.6 + 2.0 / 111.0])
        along, _offset = route_stops.project_stops(line, np.array([77.2, 77.2]), lats)
        # The caller passes them in schedule order; this function must not reorder them.
        assert along[0] > along[1]

    def test_a_stop_past_the_end_clamps_to_the_terminus(self):
        line = meridian(10.0)
        along, offset = route_stops.project_stops(
            line, np.array([77.2]), np.array([28.6 + 20.0 / 111.0])
        )
        assert along[0] == pytest.approx(line.length, rel=1e-6)
        assert offset[0] > 1_000  # and its distance from the path reveals that it is off the end


class TestThresholds:
    def test_a_distant_stop_is_beyond_the_offset_limit(self):
        assert route_stops.MAX_STOP_OFFSET_M < 400

    def test_the_order_agreement_bar_is_strict(self):
        assert route_stops.MIN_MONOTONIC_PCT >= 90


def test_missing_inputs_say_what_to_run(tmp_path):
    import duckdb

    with duckdb.connect() as con, pytest.raises(FileNotFoundError, match="static_gtfs"):
        route_stops.register(con, tmp_path, tmp_path / "shapes.parquet")
