"""The headline reliability table, and the one aggregation choice it rests on."""

from __future__ import annotations

import duckdb
import pandas as pd
import pytest

from analytics import headline


def warehouse(rows) -> duckdb.DuckDBPyConnection:
    """(route_id, route_key, direction_id, band, headways, awt, typical) -> a stand-in warehouse."""
    df = pd.DataFrame(
        rows,
        columns=[
            "route_id",
            "route_key",
            "direction_id",
            "time_band",
            "headways",
            "awt_min",
            "typical_headway_min",
        ],
    )
    df["service_date"] = "2026-12-17"
    df["route_short_name"] = df["route_key"] + "UP"
    df["bunching_pct"] = 10.0
    df["gap_pct"] = 20.0
    con = duckdb.connect(":memory:")
    con.register("_r", df)
    con.execute("create table mart_route_reliability as select * from _r")
    con.execute("""
        create table mart_point_wait as
        select '2026-12-17' as service_date, 's1' as stop_id, 'Stop One' as stop_name,
               5.0 as awt_min, 4.0 as mean_headway_min
    """)
    return con


class TestUnevenness:
    def test_an_evenly_spaced_route_scores_one(self):
        # A passenger arriving at random waits half the headway, whatever the frequency.
        assert headline.unevenness(5.0, 10.0) == pytest.approx(1.0)
        assert headline.unevenness(15.0, 30.0) == pytest.approx(1.0)

    def test_waiting_the_whole_headway_scores_two(self):
        assert headline.unevenness(10.0, 10.0) == pytest.approx(2.0)


class TestBands:
    def test_each_route_counts_once_however_busy(self):
        """The choice that matters: the mean is over routes, not weighted by headways.

        One enormous even route and one small terrible one. Weighted by headways the band would
        read as nearly even, because the big route drowns the small one out.
        """
        con = warehouse(
            [
                ("1", "101", 1, "night", 100_000, 5.0, 10.0),
                ("2", "102", 1, "night", 100, 20.0, 10.0),
            ]
        )
        df = headline.bands(con)
        assert len(df) == 1
        row = df.iloc[0]
        assert row.awt_min == pytest.approx(12.5)
        assert row.typical_min == pytest.approx(10.0)
        assert row.unevenness == pytest.approx(2.5)

    def test_bands_come_out_in_clock_order(self):
        con = warehouse(
            [
                ("1", "101", 1, "night", 100, 5.0, 10.0),
                ("2", "102", 1, "early", 100, 5.0, 10.0),
                ("3", "103", 1, "pm_peak", 100, 5.0, 10.0),
            ]
        )
        assert list(headline.bands(con)["time_band"]) == ["early", "pm_peak", "night"]

    def test_a_band_absent_from_the_data_is_absent_from_the_table(self):
        con = warehouse([("1", "101", 1, "midday", 100, 5.0, 10.0)])
        assert list(headline.bands(con)["time_band"]) == ["midday"]

    def test_the_two_directions_of_one_bus_number_are_two_route_directions(self):
        con = warehouse(
            [
                ("1", "101", 1, "night", 100, 5.0, 10.0),
                ("2", "101", 0, "night", 100, 5.0, 10.0),
            ]
        )
        assert int(headline.bands(con).iloc[0].directions) == 2


class TestBandTable:
    def test_the_label_is_the_readable_one(self):
        con = warehouse([("1", "101", 1, "pm_peak", 100, 5.0, 10.0)])
        text = headline.band_table(headline.bands(con))
        assert "Evening peak (16-21)" in text
        assert "pm_peak" not in text

    def test_an_unknown_band_falls_back_to_its_own_name(self):
        df = pd.DataFrame(
            [
                {
                    "time_band": "graveyard",
                    "directions": 1,
                    "headways": 10,
                    "awt_min": 5.0,
                    "typical_min": 10.0,
                    "bunching_pct": 1.0,
                    "gap_pct": 2.0,
                    "unevenness": 1.0,
                }
            ]
        )
        assert "graveyard" in headline.band_table(df)


class TestReport:
    def test_it_names_the_evenest_and_the_most_uneven_band(self):
        con = warehouse(
            [
                ("1", "101", 1, "early", 100, 5.0, 10.0),
                ("2", "102", 1, "night", 100, 10.0, 10.0),
            ]
        )
        text = headline.report(con)
        assert "Evenest band: **Early (04-07)** at 1.00x" in text
        assert "Most uneven: **Night (21-04)** at 2.00x" in text

    def test_bus_numbers_are_fewer_than_route_directions(self):
        con = warehouse(
            [
                ("1", "101", 1, "night", 100, 5.0, 10.0),
                ("2", "101", 0, "night", 100, 5.0, 10.0),
            ]
        )
        text = headline.report(con)
        assert "| route directions | 2 |" in text
        assert "| bus numbers | 1 |" in text
