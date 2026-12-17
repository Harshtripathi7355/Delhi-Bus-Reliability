import numpy as np
import pandas as pd
import pytest

from app.live import COLUMNS, mark_bunched, moving, summary


def live(rows):
    df = pd.DataFrame(rows, columns=["vehicle_id", "route_id", "lat", "lon"])
    for c in COLUMNS:
        if c not in df.columns:
            df[c] = 0 if c == "age_s" else None
    return df


def test_two_buses_nose_to_tail_are_both_bunched():
    # 28.6000 and 28.6009 are about 100 m apart.
    df = live([
        ["a", "641", 28.6000, 77.2000],
        ["b", "641", 28.6009, 77.2000],
    ])
    assert mark_bunched(df)["bunched"].tolist() == [True, True]


def test_buses_far_apart_are_not_bunched():
    df = live([
        ["a", "641", 28.6000, 77.2000],
        ["b", "641", 28.6500, 77.2000],  # ~5.5 km
    ])
    assert mark_bunched(df)["bunched"].tolist() == [False, False]


def test_the_other_direction_does_not_count():
    # 641 and 642 are the two directions of one route. Two buses at the same spot going opposite
    # ways is a crossing, not bunching.
    df = live([
        ["a", "641", 28.6000, 77.2000],
        ["b", "642", 28.6000, 77.2000],
    ])
    assert mark_bunched(df)["bunched"].tolist() == [False, False]


def test_a_different_route_does_not_count():
    df = live([
        ["a", "641", 28.6000, 77.2000],
        ["b", "999", 28.6000, 77.2000],
    ])
    assert not mark_bunched(df)["bunched"].any()


def test_one_bus_on_a_route_is_never_bunched():
    assert not mark_bunched(live([["a", "641", 28.6, 77.2]]))["bunched"].any()


def test_a_bus_with_no_route_is_left_alone():
    df = live([
        ["a", None, 28.6000, 77.2000],
        ["b", None, 28.6001, 77.2000],
    ])
    assert not mark_bunched(df)["bunched"].any()


def test_only_the_close_pair_in_a_crowded_route_is_flagged():
    df = live([
        ["a", "641", 28.6000, 77.2000],
        ["b", "641", 28.6005, 77.2000],   # ~55 m from a
        ["c", "641", 28.7000, 77.2000],   # 11 km away
    ])
    out = mark_bunched(df).set_index("vehicle_id")["bunched"]
    assert out["a"] and out["b"] and not out["c"]


def test_the_radius_is_what_decides_it():
    df = live([
        ["a", "641", 28.6000, 77.2000],
        ["b", "641", 28.6027, 77.2000],   # ~300 m
    ])
    assert not mark_bunched(df, radius_m=250)["bunched"].any()
    assert mark_bunched(df, radius_m=400)["bunched"].all()


def test_distance_is_measured_along_longitude_too():
    # 0.0010 deg of longitude at Delhi's latitude is about 98 m, not 111 m: the cos(lat) factor
    # has to be there or east-west pairs read as further apart than they are.
    df = live([
        ["a", "641", 28.6000, 77.2000],
        ["b", "641", 28.6000, 77.2010],
    ])
    assert mark_bunched(df, radius_m=110)["bunched"].all()


def test_an_empty_table_has_a_bunched_column_all_the_same():
    out = mark_bunched(live([]))
    assert out.empty and "bunched" in out.columns


def test_summary_counts_what_the_map_shows():
    df = mark_bunched(live([
        ["a", "641", 28.6000, 77.2000],
        ["b", "641", 28.6005, 77.2000],
        ["c", "999", 28.7000, 77.3000],
    ]))
    df["age_s"] = [10, 20, 95]
    s = summary(df)
    assert s == {"buses": 3, "routes": 2, "bunched": 2, "bunched_pct": 66.7, "oldest_age_s": 95}


def test_summary_of_nothing():
    assert summary(pd.DataFrame())["buses"] == 0


@pytest.mark.parametrize("n", [2, 5, 30])
def test_every_bus_at_one_spot_is_bunched(n):
    df = live([[f"v{i}", "641", 28.6, 77.2] for i in range(n)])
    assert mark_bunched(df)["bunched"].all()
    assert np.isfinite(df["lat"]).all()


def test_a_dead_postgres_is_an_unavailable_not_a_crash():
    # The app shows a message and keeps working when the stack is down, which is most of the time.
    from app.live import LiveStateUnavailable, fetch

    with pytest.raises(LiveStateUnavailable):
        fetch("postgresql://nobody:nobody@127.0.0.1:1/nothing")


# --- standing buses ------------------------------------------------------------------------


def with_step(rows):
    df = live([r[:4] for r in rows])
    df["step_m"] = [r[4] for r in rows]
    df["step_s"] = [r[5] for r in rows]
    return df


def test_a_parked_bus_is_not_moving():
    df = with_step([
        ["parked", "641", 28.6, 77.2, 0.5, 30],      # 0.06 km/h
        ["running", "641", 28.7, 77.2, 250.0, 30],   # 30 km/h
    ])
    assert moving(df)["vehicle_id"].tolist() == ["running"]


def test_a_bus_with_no_previous_fix_counts_as_standing():
    # step_m is null on a bus's first fix: it has not been seen to move, so it is not claimed to.
    df = with_step([["new", "641", 28.6, 77.2, None, None]])
    assert moving(df).empty


def test_a_zero_second_step_does_not_divide_by_zero_either():
    df = with_step([["odd", "641", 28.6, 77.2, 100.0, 0]])
    assert moving(df).empty


def test_the_speed_threshold_is_what_decides_it():
    df = with_step([["crawling", "641", 28.6, 77.2, 25.0, 30]])  # 3 km/h
    assert len(moving(df, min_kmph=2.0)) == 1
    assert moving(df, min_kmph=5.0).empty


def test_a_depot_of_parked_buses_stops_reading_as_bunching():
    # The failure this filter exists for: six of one route's buses in a yard, metres apart.
    yard = [[f"p{i}", "641", 28.6000 + i * 0.0001, 77.2000, 0.0, 30] for i in range(6)]
    df = with_step(yard)
    assert mark_bunched(df)["bunched"].all()
    assert mark_bunched(moving(df))["bunched"].sum() == 0
