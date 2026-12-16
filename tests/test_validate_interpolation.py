import numpy as np

from analytics.validate_interpolation import compare_trip


def test_a_bus_at_constant_speed_loses_nothing_when_fixes_are_dropped():
    # 20 fixes, 30 s and 300 m apart: interpolation is exact on a straight run,
    # so dropping every other fix must change nothing.
    ts = np.arange(20, dtype=float) * 30
    dist = np.arange(20, dtype=float) * 300
    res = compare_trip(dist, ts, keep_every=2, spacing=500.0)
    assert not res.empty
    assert res["abs_err_s"].max() < 1e-6
    assert (res["gap_s"] == 60).all()


def test_error_appears_when_the_bus_changes_speed_between_kept_fixes():
    # The bus stops dead for one interval. The sparse version cannot see the stop,
    # so it spreads the movement evenly and misplaces the crossing.
    ts = np.array([0.0, 30.0, 60.0, 90.0])
    dist = np.array([0.0, 0.0, 0.0, 1200.0])  # still, still, still, then a dash
    res = compare_trip(dist, ts, keep_every=3, spacing=500.0)
    assert not res.empty
    assert res["abs_err_s"].max() > 10


def test_no_comparison_when_there_is_nothing_to_compare():
    assert compare_trip(np.array([0.0, 100.0]), np.array([0.0, 30.0]), 2, 500.0).empty
