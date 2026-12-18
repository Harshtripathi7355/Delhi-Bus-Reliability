import numpy as np
import pandas as pd
import pytest
from shapely import LineString

from analytics.crossings import (
    ambiguous_among,
    ambiguous_points,
    crossings_at,
    crossings_for_trip,
    trip_groups,
)


def test_interpolates_a_single_crossing():
    # Fix at 400 m (t=0) and 600 m (t=20 s): the 500 m point is crossed halfway, at t=10.
    ref, ts, gap = crossings_for_trip(np.array([400.0, 600.0]), np.array([0.0, 20.0]))
    assert ref.tolist() == [500.0]
    assert ts.tolist() == [10.0]
    assert gap.tolist() == [20]


def test_several_points_in_one_step():
    # 300 m -> 1,800 m in 60 s crosses 500, 1,000 and 1,500.
    ref, ts, _ = crossings_for_trip(np.array([300.0, 1800.0]), np.array([0.0, 60.0]))
    assert ref.tolist() == [500.0, 1000.0, 1500.0]
    assert ts == pytest.approx([8.0, 28.0, 48.0])


def test_exact_hit_counts_once():
    ref, ts, _ = crossings_for_trip(np.array([400.0, 500.0, 700.0]), np.array([0.0, 10.0, 30.0]))
    assert ref.tolist() == [500.0]  # d1 < d <= d2, so the boundary belongs to the first step
    assert ts.tolist() == [10.0]


def test_backward_movement_is_ignored():
    # A loop or GPS wobble that goes back past 500 m must not invent a crossing.
    ref, _, _ = crossings_for_trip(np.array([600.0, 400.0]), np.array([0.0, 20.0]))
    assert ref.size == 0


def test_backward_then_forward_crosses_once():
    dist = np.array([600.0, 400.0, 900.0])
    ref, ts, _ = crossings_for_trip(dist, np.array([0.0, 20.0, 40.0]))
    assert ref.tolist() == [500.0]  # only the forward step counts
    assert ts.tolist() == [24.0]


def test_long_gaps_are_not_interpolated():
    ref, _, _ = crossings_for_trip(np.array([0.0, 5000.0]), np.array([0.0, 1000.0]))
    assert ref.size == 0  # 1,000 s gap is over MAX_GAP_S


def test_gap_is_reported_per_crossing():
    dist = np.array([0.0, 400.0, 1200.0])
    ts_in = np.array([0.0, 30.0, 330.0])  # second step spans 300 s
    ref, _, gap = crossings_for_trip(dist, ts_in)
    assert ref.tolist() == [500.0, 1000.0]
    assert gap.tolist() == [300, 300]


@pytest.mark.parametrize("dist", [np.array([]), np.array([100.0])])
def test_too_few_fixes(dist):
    ref, _, _ = crossings_for_trip(dist, np.zeros(dist.size))
    assert ref.size == 0


def test_stationary_bus_makes_no_crossings():
    ref, _, _ = crossings_for_trip(np.full(5, 500.0), np.arange(5.0) * 30)
    assert ref.size == 0


def test_a_point_is_crossed_once_per_trip():
    # A bus manoeuvring at a terminal: forward past 500, back, forward past 500 again.
    dist = np.array([400.0, 600.0, 450.0, 700.0])
    ts_in = np.array([0.0, 20.0, 40.0, 60.0])
    ref, ts_out, _ = crossings_for_trip(dist, ts_in)
    assert ref.tolist() == [500.0]
    assert ts_out.tolist() == [10.0]  # the first crossing, not the later one


def test_crossings_stay_in_time_order():
    ref, ts_out, _ = crossings_for_trip(np.array([100.0, 2600.0]), np.array([0.0, 100.0]))
    assert ref.tolist() == [500.0, 1000.0, 1500.0, 2000.0, 2500.0]
    assert list(ts_out) == sorted(ts_out)


# --- reference points where a path passes close to itself ---------------------------------


def test_a_straight_path_has_no_ambiguous_points():
    line = LineString([(0, 0), (20_000, 0)])
    assert ambiguous_points(line).size == 0


def test_an_out_and_back_is_ambiguous_throughout():
    # Out 10 km and back along a road 40 m to the side: every point has a twin 40 m away, far
    # enough along the line to be a different place.
    line = LineString([(0, 0), (10_000, 0), (10_000, 40), (0, 40)])
    ambig = ambiguous_points(line)
    # Only the ends are exempt, where the two strands are within one reference point of each other.
    assert ambig.size >= 0.8 * (line.length // 500)


def test_a_path_that_merely_bends_back_far_away_is_fine():
    # Out 10 km and back 2 km to the side: it never comes near itself.
    line = LineString([(0, 0), (10_000, 0), (10_000, 2_000), (0, 2_000)])
    assert ambiguous_points(line).size == 0


def test_only_the_doubled_back_stretch_is_flagged():
    # Out 6 km, back 2 km along a road 60 m to the side, then away: only the doubled-back
    # stretch and its twin are ambiguous, which is 4-8 km along the line.
    line = LineString(
        [(0, 0), (6_000, 0), (6_000, 60), (4_000, 60), (4_000, 2_000), (0, 2_000)]
    )
    ambig = set(ambiguous_points(line).tolist())
    assert {4_000, 4_500, 5_000, 5_500, 6_500, 7_000, 7_500, 8_000} <= ambig
    assert not ambig & {500, 1_000, 2_000, 3_000, 10_000, 12_000, 13_000}
    # The tip of the hairpin is not ambiguous: its twin is 60 m further along the line, not a
    # different place, so there is nothing to confuse it with.
    assert 6_000 not in ambig


def test_a_self_crossing_between_reference_points_is_not_flagged():
    # The spur rejoins 50 m from the start, but the nearest reference point is 430 m back along
    # the line and nowhere near the other strand. Nothing is flagged, and nothing should be:
    # the flag is about reference points, not about every place a path touches itself.
    line = LineString([(0, 0), (6_000, 0), (6_000, 3_000), (50, 3_000), (50, 20)])
    assert ambiguous_points(line).size == 0


def test_the_radius_and_separation_are_what_decide_it():
    line = LineString([(0, 0), (10_000, 0), (10_000, 150), (0, 150)])
    assert ambiguous_points(line, radius_m=100).size == 0  # 150 m apart: not near itself
    assert ambiguous_points(line, radius_m=200).size > 0
    # Raise the separation past the length of the path and nothing can qualify.
    assert ambiguous_points(line, radius_m=200, separation_m=60_000).size == 0


# --- reference points that are not evenly spaced (real stops) --------------------------------


class TestCrossingsAtArbitraryPoints:
    def test_a_stop_is_crossed_at_the_interpolated_time(self):
        # One step from 0 m at t=0 to 1000 m at t=100. A stop at 250 m is crossed at t=25.
        ref, ts, gap = crossings_at(
            np.array([0.0, 1000.0]), np.array([0.0, 100.0]), np.array([250.0])
        )
        assert ref.tolist() == [250.0]
        assert ts[0] == pytest.approx(25.0)
        assert gap.tolist() == [100]

    def test_unevenly_spaced_stops_are_all_picked_up(self):
        # Stops clustered near the start, sparse later -- the usual shape of a bus route.
        refs = np.array([100.0, 150.0, 220.0, 900.0])
        ref, ts, _gap = crossings_at(np.array([0.0, 1000.0]), np.array([0.0, 100.0]), refs)
        assert ref.tolist() == refs.tolist()
        assert ts == pytest.approx([10.0, 15.0, 22.0, 90.0])

    def test_a_stop_behind_the_bus_is_not_crossed(self):
        ref, _ts, _gap = crossings_at(
            np.array([500.0, 1000.0]), np.array([0.0, 100.0]), np.array([250.0])
        )
        assert ref.size == 0

    def test_a_stop_beyond_the_trip_is_not_crossed(self):
        ref, _ts, _gap = crossings_at(
            np.array([0.0, 500.0]), np.array([0.0, 100.0]), np.array([900.0])
        )
        assert ref.size == 0

    def test_a_stop_exactly_on_a_fix_is_counted_once(self):
        """The half-open interval matters: 500 m sits on the middle fix of three."""
        ref, ts, _gap = crossings_at(
            np.array([0.0, 500.0, 1000.0]), np.array([0.0, 50.0, 100.0]), np.array([500.0])
        )
        assert ref.tolist() == [500.0]
        assert ts[0] == pytest.approx(50.0)

    def test_no_stops_means_no_crossings(self):
        ref, _ts, _gap = crossings_at(
            np.array([0.0, 1000.0]), np.array([0.0, 100.0]), np.empty(0)
        )
        assert ref.size == 0

    def test_a_long_hole_in_the_data_is_not_interpolated_across(self):
        ref, _ts, _gap = crossings_at(
            np.array([0.0, 1000.0]), np.array([0.0, 2000.0]), np.array([250.0]), max_gap_s=900
        )
        assert ref.size == 0

    def test_a_bus_turning_at_a_terminal_crosses_a_stop_once(self):
        # Out to 900, back to 400, out again past 900.
        dist = np.array([0.0, 900.0, 400.0, 1000.0])
        ts = np.array([0.0, 90.0, 120.0, 200.0])
        ref, cross, _gap = crossings_at(dist, ts, np.array([800.0]))
        assert ref.tolist() == [800.0]
        assert cross[0] == pytest.approx(80.0)  # the first pass, not the second

    def test_uniform_spacing_gives_the_same_answer_either_way(self):
        """crossings_for_trip is now a thin wrapper; prove the two agree."""
        rng = np.random.default_rng(7)
        dist = np.sort(rng.uniform(0, 12_000, 60))
        ts = np.sort(rng.uniform(0, 2_400, 60))
        a = crossings_for_trip(dist, ts, spacing=500.0)
        refs = np.arange(500.0, dist.max() + 500.0, 500.0)
        b = crossings_at(dist, ts, refs)
        assert a[0].tolist() == b[0].tolist()
        assert a[1] == pytest.approx(b[1])


class TestAmbiguousAmongStops:
    def test_a_stop_on_a_doubled_back_stretch_is_flagged(self):
        # Out 5 km and back along the same road: every stop has a twin on the return leg.
        line = LineString([(0, 0), (5_000, 0), (0, 10)])
        flagged = ambiguous_among(line, np.array([1_000.0, 2_000.0, 3_000.0]))
        assert flagged.size == 3

    def test_a_stop_on_a_straight_route_is_not_flagged(self):
        line = LineString([(0, 0), (10_000, 0)])
        assert ambiguous_among(line, np.array([1_000.0, 5_000.0])).size == 0

    def test_no_stops_is_handled(self):
        line = LineString([(0, 0), (10_000, 0)])
        assert ambiguous_among(line, np.empty(0)).size == 0


class TestTripGroups:
    """A trip id comes back every day, so a day has to be part of the key."""

    @staticmethod
    def fixes(rows) -> pd.DataFrame:
        return pd.DataFrame(rows, columns=["service_date", "trip_id", "vehicle_ts"])

    def test_one_id_on_two_days_is_two_trajectories(self):
        df = self.fixes(
            [
                ("2026-12-14", "3415_22_47_398", 100.0),
                ("2026-12-14", "3415_22_47_398", 130.0),
                ("2026-12-17", "3415_22_47_398", 259_300.0),
                ("2026-12-17", "3415_22_47_398", 259_330.0),
            ]
        )
        groups = list(trip_groups(df))
        assert len(groups) == 2
        assert {k for k, _ in groups} == {
            ("2026-12-14", "3415_22_47_398"),
            ("2026-12-17", "3415_22_47_398"),
        }
        assert all(len(g) == 2 for _, g in groups)

    def test_two_ids_on_one_day_stay_apart(self):
        df = self.fixes(
            [
                ("2026-12-17", "a", 1.0),
                ("2026-12-17", "b", 2.0),
            ]
        )
        assert len(list(trip_groups(df))) == 2

    def test_the_key_carries_the_day_first(self):
        df = self.fixes([("2026-12-17", "a", 1.0)])
        (key, _), = list(trip_groups(df))
        assert key == ("2026-12-17", "a")
