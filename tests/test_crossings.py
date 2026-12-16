import numpy as np
import pytest

from analytics.crossings import crossings_for_trip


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
