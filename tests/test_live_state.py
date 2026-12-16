import pandas as pd
import pytest

from stream.live_state import (
    STATE_COLUMNS,
    UPSERT_STATE,
    latest_per_vehicle,
    route_minutes,
    route_pair,
)


def fixes(rows):
    cols = ["vehicle_id", "label", "trip_id", "route_id", "lat", "lon", "bearing",
            "vehicle_ts", "feed_ts", "step_m", "step_s"]
    return pd.DataFrame(rows, columns=cols)


def test_route_id_splits_into_pair_and_direction():
    assert route_pair(641) == (321, 1)
    assert route_pair(642) == (321, 0)
    assert route_pair("2124") == (1062, 0)


@pytest.mark.parametrize("bad", [None, "", "DL1PD", float("nan")])
def test_a_non_numeric_route_id_has_no_pair(bad):
    assert route_pair(bad) == (None, None)


def test_only_the_newest_fix_per_bus_survives():
    df = fixes([
        ["b1", "DL1", "t1", "641", 28.6, 77.2, 90.0, 100, 101, 50.0, 30],
        ["b1", "DL1", "t1", "641", 28.7, 77.3, 91.0, 200, 201, 60.0, 30],
        ["b2", "DL2", "t2", "642", 28.5, 77.1, 10.0, 150, 151, 10.0, 30],
    ])
    out = latest_per_vehicle(df)
    assert list(out.columns) == STATE_COLUMNS
    assert len(out) == 2
    b1 = out[out.vehicle_id == "b1"].iloc[0]
    assert b1.vehicle_ts == 200 and b1.lat == 28.7
    assert b1.route_pair == 321 and b1.direction == 1


def test_fixes_arriving_out_of_order_still_pick_the_newest():
    df = fixes([
        ["b1", None, None, "641", 1.0, 1.0, None, 300, 300, None, None],
        ["b1", None, None, "641", 2.0, 2.0, None, 100, 100, None, None],
    ])
    assert latest_per_vehicle(df).iloc[0].vehicle_ts == 300


def test_an_empty_batch_gives_an_empty_frame_with_the_right_shape():
    out = latest_per_vehicle(fixes([]))
    assert out.empty and list(out.columns) == STATE_COLUMNS


def test_the_upsert_refuses_to_move_a_bus_backwards():
    # The guard is the whole reason a replayed batch is safe; assert it is actually in the SQL.
    assert "excluded.vehicle_ts > live_vehicle_state.vehicle_ts" in UPSERT_STATE
    assert "ON CONFLICT (vehicle_id) DO UPDATE" in UPSERT_STATE


def test_route_minutes_counts_buses_and_averages_real_speed():
    df = fixes([
        ["b1", None, None, "641", 1.0, 1.0, None, 60, 60, 100.0, 10],   # 36 km/h
        ["b2", None, None, "641", 1.0, 1.0, None, 90, 90, 200.0, 10],   # 72 km/h
        ["b3", None, None, "642", 1.0, 1.0, None, 60, 60, 50.0, 10],
    ])
    out = route_minutes(df).sort_values("direction").reset_index(drop=True)
    assert len(out) == 2
    one = out[out.direction == 1].iloc[0]
    assert one.route_pair == 321 and one.buses == 2
    assert one.avg_speed_kmph == pytest.approx(54.0)


def test_a_minute_boundary_splits_the_counts():
    df = fixes([
        ["b1", None, None, "641", 1.0, 1.0, None, 59, 59, 10.0, 10],
        ["b1", None, None, "641", 1.0, 1.0, None, 61, 61, 10.0, 10],
    ])
    assert len(route_minutes(df)) == 2


def test_buses_with_no_usable_route_id_are_left_out_of_the_minute_counts():
    df = fixes([["b1", None, None, None, 1.0, 1.0, None, 60, 60, 10.0, 10]])
    assert route_minutes(df).empty


def test_a_zero_second_step_does_not_divide_by_zero():
    df = fixes([["b1", None, None, "641", 1.0, 1.0, None, 60, 60, 10.0, 0]])
    out = route_minutes(df)
    assert len(out) == 1 and pd.isna(out.iloc[0].avg_speed_kmph)
