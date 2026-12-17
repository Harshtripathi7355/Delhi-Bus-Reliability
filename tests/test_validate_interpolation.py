import numpy as np

from analytics.validate_interpolation import compare_trip

# The reference points to measure at. Explicit, because the pipeline now measures at real stops
# and `compare_trip` takes whatever set of distances it is given.
EVERY_500_M = np.arange(500.0, 20_000.0, 500.0)


def test_a_bus_at_constant_speed_loses_nothing_when_fixes_are_dropped():
    # 20 fixes, 30 s and 300 m apart: interpolation is exact on a straight run,
    # so dropping every other fix must change nothing.
    ts = np.arange(20, dtype=float) * 30
    dist = np.arange(20, dtype=float) * 300
    res = compare_trip(dist, ts, keep_every=2, refs=EVERY_500_M)
    assert not res.empty
    assert res["abs_err_s"].max() < 1e-6
    assert (res["gap_s"] == 60).all()


def test_error_appears_when_the_bus_changes_speed_between_kept_fixes():
    # The bus stops dead for one interval. The sparse version cannot see the stop,
    # so it spreads the movement evenly and misplaces the crossing.
    ts = np.array([0.0, 30.0, 60.0, 90.0])
    dist = np.array([0.0, 0.0, 0.0, 1200.0])  # still, still, still, then a dash
    res = compare_trip(dist, ts, keep_every=3, refs=EVERY_500_M)
    assert not res.empty
    assert res["abs_err_s"].max() > 10


def test_no_comparison_when_there_is_nothing_to_compare():
    assert compare_trip(
        np.array([0.0, 100.0]), np.array([0.0, 30.0]), 2, EVERY_500_M
    ).empty


def test_unevenly_spaced_stops_are_compared_just_the_same():
    """What changed with the static feed: the reference points are real stops now."""
    ts = np.arange(20, dtype=float) * 30
    dist = np.arange(20, dtype=float) * 300
    stops = np.array([120.0, 700.0, 1_900.0, 2_050.0, 4_800.0])
    res = compare_trip(dist, ts, keep_every=2, refs=stops)
    assert sorted(res["ref_point_m"]) == sorted(stops[stops <= dist.max()])
    # Constant speed, so still exact.
    assert res["abs_err_s"].max() < 1e-6


def test_a_stop_nobody_reached_is_not_compared():
    ts = np.arange(5, dtype=float) * 30
    dist = np.arange(5, dtype=float) * 100  # only reaches 400 m
    res = compare_trip(dist, ts, keep_every=2, refs=np.array([200.0, 9_000.0]))
    assert res["ref_point_m"].tolist() == [200.0]
