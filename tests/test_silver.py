"""The silver layer: dedupe, the service day, and the rules that reject a fix.

Everything published rests on this one query, and it had no test at all. The rules it applies are
destructive -- a rejected fix carries a reason but is excluded from every number downstream -- and
two of them have already been wrong in ways nothing noticed: the geofence cut below the operator's
own northernmost stop (see tests/test_geofence.py), and the 04:00 service-day cutoff decides which
day a night bus belongs to, which is what makes "the night is the most uneven band" a statement
about nights rather than an artefact of where the day is cut.

The fixtures are a handful of rows written to a parquet file, so this exercises the real SQL
against DuckDB rather than a re-implementation of it.
"""

from __future__ import annotations

import duckdb
import pandas as pd
import pytest

from analytics.silver import JUMP_KMPH, NCR, STALE_S, build_sql

# Connaught Place, comfortably inside the service box.
LAT, LON = 28.6315, 77.2167


def row(**over) -> dict:
    base = {
        "schema_version": 1,
        "feed_ts": 1_797_000_000,
        "ingest_ts_ms": 1_797_000_000_000,
        "entity_id": "e1",
        "vehicle_id": "DL1PD0001",
        "label": "7UP",
        "trip_id": "t1",
        "route_id": "7",
        "start_date": "20261217",
        "start_time": "09:00:00",
        "schedule_relationship": "ADDED",
        "lat": LAT,
        "lon": LON,
        "speed_mps": 5.0,
        "bearing": 90.0,
        "vehicle_ts": 1_797_000_000,
        "raw_ref": "x",
    }
    base.update(over)
    return base


def run(tmp_path, rows) -> pd.DataFrame:
    src = tmp_path / "positions.parquet"
    pd.DataFrame(rows).to_parquet(src, index=False)
    con = duckdb.connect(":memory:")
    try:
        return con.execute(build_sql([src.as_posix()])).df()
    finally:
        con.close()


class TestDedupe:
    def test_a_fix_repeated_across_snapshots_becomes_one_row(self, tmp_path):
        """The feed resends a bus's last fix until it reports a new one."""
        rows = [row(feed_ts=1_797_000_000 + 30 * i) for i in range(4)]
        df = run(tmp_path, rows)
        assert len(df) == 1
        assert int(df["times_repeated"].iloc[0]) == 4

    def test_the_earliest_sighting_is_the_one_kept(self, tmp_path):
        """feed_ts is the first snapshot that carried the fix, so lag measures real lateness."""
        rows = [row(feed_ts=1_797_000_100), row(feed_ts=1_797_000_010)]
        df = run(tmp_path, rows)
        assert int(df["feed_ts"].iloc[0]) == 1_797_000_010
        assert int(df["feed_lag_s"].iloc[0]) == 10

    def test_two_vehicles_at_the_same_instant_stay_separate(self, tmp_path):
        df = run(tmp_path, [row(), row(vehicle_id="DL1PD0002", entity_id="e2")])
        assert len(df) == 2

    def test_one_vehicle_at_two_instants_stays_separate(self, tmp_path):
        df = run(tmp_path, [row(), row(vehicle_ts=1_797_000_030, feed_ts=1_797_000_030)])
        assert len(df) == 2


class TestTheServiceDay:
    """A service day runs 04:00 to 04:00 IST, so a 01:00 bus belongs to the night before."""

    def test_a_fix_just_before_four_belongs_to_the_previous_day(self, tmp_path):
        ts = 1_797_546_540  # 2026-12-18 03:59:00 IST
        df = run(tmp_path, [row(vehicle_ts=ts, feed_ts=ts)])
        assert str(df["service_date"].iloc[0])[:10] == "2026-12-17"

    def test_a_fix_just_after_four_starts_the_new_day(self, tmp_path):
        ts = 1_797_546_660  # 2026-12-18 04:01:00 IST
        df = run(tmp_path, [row(vehicle_ts=ts, feed_ts=ts)])
        assert str(df["service_date"].iloc[0])[:10] == "2026-12-18"

    def test_the_timestamp_is_reported_in_ist(self, tmp_path):
        ts = 1_797_546_660  # 2026-12-18 04:01:00 IST
        df = run(tmp_path, [row(vehicle_ts=ts, feed_ts=ts)])
        assert str(df["ts_ist"].iloc[0]).startswith("2026-12-18 04:01")


class TestRejectReasons:
    def test_a_good_fix_is_not_rejected(self, tmp_path):
        assert run(tmp_path, [row()])["reject_reason"].iloc[0] is None

    @pytest.mark.parametrize(
        "over, reason",
        [
            ({"lat": None}, "null_or_zero_coord"),
            ({"lat": 0.0, "lon": 0.0}, "null_or_zero_coord"),
            ({"lat": 12.97, "lon": 77.59}, "outside_ncr"),  # Bengaluru
            ({"vehicle_ts": 1_797_000_060}, "vehicle_ts_in_future"),
            ({"vehicle_ts": 1_797_000_000 - STALE_S - 1}, "stale"),
            ({"trip_id": None}, "no_trip"),
            ({"route_id": None}, "no_trip"),
        ],
    )
    def test_each_rule_fires(self, tmp_path, over, reason):
        assert run(tmp_path, [row(**over)])["reject_reason"].iloc[0] == reason

    def test_a_fix_exactly_at_the_stale_limit_is_kept(self, tmp_path):
        """The rule is "more than" STALE_S, so the boundary itself is good."""
        df = run(tmp_path, [row(vehicle_ts=1_797_000_000 - STALE_S)])
        assert df["reject_reason"].iloc[0] is None

    def test_the_box_edges_are_inclusive(self, tmp_path):
        df = run(tmp_path, [row(lat=NCR["lat_max"], lon=NCR["lon_max"])])
        assert df["reject_reason"].iloc[0] is None

    def test_the_most_basic_problem_is_the_one_reported(self, tmp_path):
        """A fix with no coordinates and no trip is reported as the coordinate problem."""
        df = run(tmp_path, [row(lat=None, trip_id=None)])
        assert df["reject_reason"].iloc[0] == "null_or_zero_coord"


class TestMovement:
    @staticmethod
    def pair(step_s: int, dlat: float):
        t = 1_797_000_000
        return [
            row(vehicle_ts=t, feed_ts=t),
            row(vehicle_ts=t + step_s, feed_ts=t + step_s, lat=LAT + dlat, entity_id="e2"),
        ]

    def test_the_first_fix_of_a_vehicle_has_no_step(self, tmp_path):
        df = run(tmp_path, [row()])
        assert pd.isna(df["step_m"].iloc[0])
        assert pd.isna(df["implied_kmph"].iloc[0])

    def test_a_plausible_step_is_measured_in_metres(self, tmp_path):
        # 0.009 degrees of latitude is almost exactly 1 km.
        df = run(tmp_path, self.pair(60, 0.009)).sort_values("vehicle_ts")
        assert float(df["step_m"].iloc[1]) == pytest.approx(1_000, rel=0.02)
        assert float(df["implied_kmph"].iloc[1]) == pytest.approx(60, rel=0.02)

    def test_a_teleport_is_a_gps_jump(self, tmp_path):
        # 1 km in 5 s is 720 km/h.
        df = run(tmp_path, self.pair(5, 0.009)).sort_values("vehicle_ts")
        assert df["reject_reason"].iloc[1] == "gps_jump"
        assert float(df["implied_kmph"].iloc[1]) > JUMP_KMPH

    def test_a_parked_bus_is_not_a_jump(self, tmp_path):
        df = run(tmp_path, self.pair(30, 0.0)).sort_values("vehicle_ts")
        assert float(df["step_m"].iloc[1]) == pytest.approx(0.0, abs=1.0)
        assert df["reject_reason"].iloc[1] is None


class TestOutputShape:
    def test_rejected_rows_are_kept_with_their_reason(self, tmp_path):
        """Silver keeps every row: the rejects are the audit trail, not waste."""
        df = run(tmp_path, [row(), row(lat=0.0, lon=0.0, vehicle_id="DL1PD0002")])
        assert len(df) == 2
        assert set(df["reject_reason"].dropna()) == {"null_or_zero_coord"}

    def test_rows_come_out_in_vehicle_and_time_order(self, tmp_path):
        t = 1_797_000_000
        rows = [
            row(vehicle_id="B", vehicle_ts=t + 30, feed_ts=t + 30),
            row(vehicle_id="A", vehicle_ts=t + 60, feed_ts=t + 60),
            row(vehicle_id="A", vehicle_ts=t, feed_ts=t),
        ]
        df = run(tmp_path, rows)
        assert list(df["vehicle_id"]) == ["A", "A", "B"]
        assert list(df["vehicle_ts"]) == [t, t + 60, t + 30]
