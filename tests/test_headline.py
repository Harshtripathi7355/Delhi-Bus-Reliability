"""The headline reliability table, and the one aggregation choice it rests on."""

from __future__ import annotations

import duckdb
import pandas as pd
import pytest

from analytics import coverage, headline


def hours_of(band: str) -> list[int]:
    """The IST hours a band spans, so a fixture can say whether a band-day was fully recorded."""
    return {
        "early": [4, 5, 6],
        "am_peak": [7, 8, 9, 10],
        "midday": [11, 12, 13, 14, 15],
        "pm_peak": [16, 17, 18, 19, 20],
        "night": [21, 22, 23, 0, 1, 2, 3],
    }[band]


def crossings_sql(cover: dict[str, list[int]], day: str = "2026-12-17") -> str:
    """One crossing per (band, hour), which is all the whole-band-day filter counts."""
    values = ", ".join(
        f"('{day}', '{band}', timestamp '{day} {h:02d}:30:00')"
        for band, hrs in cover.items()
        for h in hrs
    )
    return f"""
        create table stg_crossings as
        select * from (values {values}) as t(service_date, time_band, crossing_ist)
    """


def warehouse(rows, cover: dict[str, list[int]] | None = None) -> duckdb.DuckDBPyConnection:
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
        select '2026-12-17' as service_date, 'night' as time_band, 's1' as stop_id,
               'Stop One' as stop_name, 5.0 as awt_min, 4.0 as mean_headway_min
    """)
    # Unless a test says otherwise, every band in the fixture was recorded in full, so the
    # whole-band-day filter lets everything through and the other tests measure what they mean to.
    if cover is None:
        cover = {b: hours_of(b) for b in coverage.BAND_HOURS}
    con.execute(crossings_sql(cover))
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


class TestWholeBandDays:
    """A band recorded for part of its span cannot be averaged in beside one recorded in full.

    A one-hour window cannot hold a long gap followed by another bus, so a truncated band reports
    a short wait for a reason that has nothing to do with the service. This cost the project a
    wrong table once: the five shortest evening-peak waits all came from a 19:57-21:00 sliver.
    """

    rows = [
        ("1", "101", 1, "pm_peak", 1_000, 20.0, 20.0),
        ("2", "102", 1, "night", 1_000, 5.0, 10.0),
    ]

    def test_a_fully_recorded_band_is_counted(self):
        con = warehouse(self.rows)
        assert "Evening peak (16-21)" in headline.report(con)

    def test_a_band_missing_an_hour_is_dropped(self):
        con = warehouse(
            self.rows,
            cover={"pm_peak": hours_of("pm_peak")[:-1], "night": hours_of("night")},
        )
        text = headline.report(con)
        assert "Evening peak (16-21)" not in text
        assert "Night (21-04)" in text

    def test_the_report_says_how_many_were_kept(self):
        con = warehouse(
            self.rows,
            cover={"pm_peak": hours_of("pm_peak")[:-1], "night": hours_of("night")},
        )
        assert "1 of 2 band-days qualify" in headline.report(con)
