"""The flagged stretches drawn on the app's route map."""

from __future__ import annotations

import numpy as np
import pytest
from shapely import LineString, Point

from app import route_map


def straight_line_north(length_deg: float = 0.5) -> LineString:
    """A meridian through Delhi. Long enough to carry several reference points."""
    return LineString([(77.2, 28.6), (77.2, 28.6 + length_deg)])


class TestFlaggedSpans:
    def test_nothing_flagged_is_no_spans(self):
        assert route_map.flagged_spans([], 10_000) == []

    def test_one_point_covers_half_a_spacing_either_side(self):
        assert route_map.flagged_spans([2_000], 10_000) == [(1_750.0, 2_250.0)]

    def test_neighbouring_points_merge_into_one_span(self):
        assert route_map.flagged_spans([2_000, 2_500, 3_000], 10_000) == [(1_750.0, 3_250.0)]

    def test_separated_points_stay_separate(self):
        assert route_map.flagged_spans([2_000, 8_000], 10_000) == [
            (1_750.0, 2_250.0),
            (7_750.0, 8_250.0),
        ]

    def test_spans_are_clipped_to_the_path(self):
        # A point at the very start would otherwise run to -250 m, which line_interpolate_point
        # reads as 250 m from the far end.
        assert route_map.flagged_spans([0, 10_000], 10_000) == [(0.0, 250.0), (9_750.0, 10_000.0)]

    def test_points_out_of_order_are_handled(self):
        assert route_map.flagged_spans([2_500, 2_000], 10_000) == [(1_750.0, 2_750.0)]

    def test_points_a_gap_apart_do_not_merge(self):
        # 2 km and 3 km are four reference points apart; the stretch between them is measured.
        assert route_map.flagged_spans([2_000, 3_000], 10_000) == [
            (1_750.0, 2_250.0),
            (2_750.0, 3_250.0),
        ]

    def test_a_point_beyond_the_path_contributes_nothing(self):
        assert route_map.flagged_spans([50_000], 10_000) == []


class TestSpanPaths:
    def test_no_flagged_points_draws_nothing(self):
        assert route_map.span_paths(straight_line_north(), []) == []

    def test_a_flagged_stretch_follows_the_path(self):
        paths = route_map.span_paths(straight_line_north(), [2_000])
        assert len(paths) == 1
        lons = [lon for lon, _ in paths[0]]
        # The path is a meridian, so every drawn point sits on it. The tolerance is the
        # projection round trip, not slack: 1e-5 degrees of longitude here is under a metre.
        assert max(abs(lon - 77.2) for lon in lons) < 1e-5

    def test_the_stretch_lands_where_the_reference_point_is(self):
        line = straight_line_north()
        metric = route_map.project(line)
        path = route_map.span_paths(line, [2_000])[0]
        along = [metric.project(Point(route_map.TO_M.transform(lon, lat))) for lon, lat in path]
        assert along[0] == pytest.approx(1_750, abs=5)
        assert along[-1] == pytest.approx(2_250, abs=5)

    def test_step_controls_how_finely_the_stretch_is_drawn(self):
        line = straight_line_north()
        coarse = route_map.span_paths(line, [2_000], step_m=250.0)
        fine = route_map.span_paths(line, [2_000], step_m=25.0)
        assert len(fine[0]) > len(coarse[0])
        # Both still start and end at the same place.
        assert fine[0][0] == pytest.approx(coarse[0][0], abs=1e-9)
        assert fine[0][-1] == pytest.approx(coarse[0][-1], abs=1e-9)

    def test_every_drawn_point_is_a_lon_lat_pair_in_delhi(self):
        paths = route_map.span_paths(straight_line_north(), [2_000, 20_000])
        flat = [p for path in paths for p in path]
        assert flat
        for lon, lat in flat:
            assert 76.5 < lon < 78.0
            assert 28.0 < lat < 29.5

    def test_merged_points_come_back_as_one_stretch(self):
        paths = route_map.span_paths(straight_line_north(), [2_000, 2_500])
        assert len(paths) == 1


class TestFlaggedShare:
    def test_nothing_flagged_is_zero(self):
        assert route_map.flagged_share([], 10_000) == 0.0

    def test_one_span_is_its_own_length(self):
        assert route_map.flagged_share([(1_000.0, 2_000.0)], 10_000) == pytest.approx(10.0)

    def test_a_zero_length_route_does_not_divide_by_zero(self):
        assert route_map.flagged_share([(0.0, 1.0)], 0.0) == 0.0

    def test_the_share_never_exceeds_a_hundred(self):
        assert route_map.flagged_share([(0.0, 20_000.0)], 10_000) == 100.0


def test_projection_preserves_length_to_within_a_tenth_of_a_percent():
    """ref_point_m came out of the same transformer, so a round trip must not move a point."""
    line = straight_line_north(0.9)  # ~100 km
    metric = route_map.project(line)
    xy = np.asarray(metric.coords)
    lon, lat = route_map.TO_WGS84.transform(xy[:, 0], xy[:, 1])
    back = route_map.project(LineString(np.column_stack([lon, lat])))
    assert back.length == pytest.approx(metric.length, rel=1e-3)


# --- spans when the reference points are real stops, unevenly spaced -------------------------


class TestSpansFromNeighbours:
    def test_a_span_runs_to_the_midpoint_of_each_neighbour(self):
        # Stops at 1000, 1200 and 2000. The flagged one at 1200 reaches 1100 and 1600.
        spans = route_map.flagged_spans(
            [1_200], 10_000, all_points_m=[1_000, 1_200, 2_000]
        )
        assert spans == [(1_100.0, 1_600.0)]

    def test_closely_spaced_stops_give_a_narrow_span(self):
        # Without neighbours this would be a 500 m span; the stops are 100 m apart.
        spans = route_map.flagged_spans([500], 10_000, all_points_m=[400, 500, 600])
        assert spans == [(450.0, 550.0)]

    def test_widely_spaced_stops_give_a_wide_span(self):
        spans = route_map.flagged_spans([5_000], 20_000, all_points_m=[1_000, 5_000, 9_000])
        assert spans == [(3_000.0, 7_000.0)]

    def test_the_first_stop_falls_back_on_its_outer_side(self):
        # No neighbour before it, so the half-spacing is used on that side only.
        spans = route_map.flagged_spans([1_000], 10_000, all_points_m=[1_000, 2_000])
        assert spans == [(750.0, 1_500.0)]

    def test_the_last_stop_falls_back_on_its_outer_side(self):
        spans = route_map.flagged_spans([2_000], 10_000, all_points_m=[1_000, 2_000])
        assert spans == [(1_500.0, 2_250.0)]

    def test_without_neighbours_the_old_half_spacing_is_used(self):
        assert route_map.flagged_spans([2_000], 10_000) == [(1_750.0, 2_250.0)]

    def test_adjacent_flagged_stops_still_merge(self):
        spans = route_map.flagged_spans(
            [1_200, 2_000], 10_000, all_points_m=[1_000, 1_200, 2_000, 3_000]
        )
        assert spans == [(1_100.0, 2_500.0)]

    def test_span_paths_passes_the_neighbours_through(self):
        line = straight_line_north(0.5)
        narrow = route_map.span_paths(line, [1_200], all_points_m=[1_100, 1_200, 1_300])
        wide = route_map.span_paths(line, [1_200], all_points_m=[0, 1_200, 5_000])
        assert len(narrow[0]) < len(wide[0])
