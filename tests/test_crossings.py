import numpy as np
import pytest
from shapely import LineString

from analytics.crossings import ambiguous_points, crossings_for_trip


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
