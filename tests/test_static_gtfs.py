"""Loading the static feed, and the route identity it carries."""

from __future__ import annotations

import duckdb
import numpy as np
import pytest
from shapely import LineString

from analytics import route_shapes, static_gtfs


@pytest.fixture
def con():
    c = duckdb.connect()
    yield c
    c.close()


def evaluate(con, sql_expr: str, value: str):
    """Run one of the SQL-building helpers against a literal.

    direction_of names its column twice, so the value is bound once per placeholder.
    """
    sql = sql_expr.replace("route_short_name", "?")
    return con.execute(f"select {sql}", [value] * sql.count("?")).fetchone()[0]


class TestRouteIdentity:
    @pytest.mark.parametrize(
        ("name", "expected"),
        [("102AUP", 1), ("102ADOWN", 0), ("119LSTL-BD-1UP", 1), ("D-5101DOWN", 0)],
    )
    def test_the_suffix_gives_the_direction(self, con, name, expected):
        assert evaluate(con, static_gtfs.direction_of("route_short_name"), name) == expected

    def test_a_route_with_no_suffix_has_no_direction(self, con):
        # 40 of 2,574 routes are like this. A null is right; forcing them to 0 would invent a
        # direction and pair them with nothing.
        assert evaluate(con, static_gtfs.direction_of("route_short_name"), "MC715") is None

    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("102AUP", "102A"),
            ("102ADOWN", "102A"),
            ("119LSTL-BD-1UP", "119LSTL-BD-1"),
            ("962ADOWN", "962A"),
        ],
    )
    def test_stripping_the_suffix_gives_the_bus_number(self, con, name, expected):
        assert evaluate(con, static_gtfs.base_of("route_short_name"), name) == expected

    def test_the_two_directions_of_one_route_share_a_key(self, con):
        base = static_gtfs.base_of("route_short_name")
        assert evaluate(con, base, "102AUP") == evaluate(con, base, "102ADOWN")

    def test_up_inside_a_name_is_not_mistaken_for_the_suffix(self, con):
        # Only a trailing UP or DOWN is the direction. A name that merely contains them is not.
        assert evaluate(con, static_gtfs.base_of("route_short_name"), "UPTOWN") == "UPTOWN"


class TestMissingFiles:
    def test_an_empty_directory_is_not_a_feed(self, tmp_path):
        assert static_gtfs.missing_files(tmp_path) == list(static_gtfs.REQUIRED)

    def test_a_complete_feed_reports_nothing_missing(self, tmp_path):
        for name in static_gtfs.REQUIRED:
            (tmp_path / name).write_text("x", encoding="utf-8")
        assert static_gtfs.missing_files(tmp_path) == []

    def test_shapes_are_not_required(self, tmp_path):
        # A feed without shapes.txt still loads; route_shapes.py is simply left with nothing.
        for name in static_gtfs.REQUIRED:
            (tmp_path / name).write_text("x", encoding="utf-8")
        assert "shapes.txt" not in static_gtfs.missing_files(tmp_path)

    def test_build_refuses_a_directory_that_is_not_a_feed(self, tmp_path):
        with pytest.raises(FileNotFoundError, match="not a GTFS feed"):
            static_gtfs.build(tmp_path, tmp_path / "out")


class TestReadCsv:
    def test_every_column_is_read_as_text(self):
        # route_id is text that looks numeric. A sniffer that makes it a bigint in one file and a
        # varchar in another is how a join silently returns nothing.
        assert "all_varchar=true" in static_gtfs.read_csv(static_gtfs.GTFS_DIR / "routes.txt")

    def test_bad_rows_are_not_skipped_quietly(self):
        assert "ignore_errors=false" in static_gtfs.read_csv(static_gtfs.GTFS_DIR / "routes.txt")


class TestFitAgainstAPath:
    def path(self) -> LineString:
        return route_shapes.to_metres(LineString([(77.2, 28.6), (77.2, 28.7)]))

    def test_points_on_the_path_fit_perfectly(self):
        line = self.path()
        lat = np.linspace(28.61, 28.69, 60)
        n, median, _p90, within = route_shapes.fit(line, np.full(lat.size, 77.2), lat)
        assert n == 60
        assert median < 1.0
        assert within == pytest.approx(100.0)

    def test_a_consistent_offset_shows_up_as_that_offset(self):
        line = self.path()
        lat = np.linspace(28.61, 28.69, 60)
        # About 200 m east at this latitude.
        lon = np.full(lat.size, 77.2 + 0.00205)
        _n, median, _p90, within = route_shapes.fit(line, lon, lat)
        assert median == pytest.approx(200, rel=0.1)
        assert within == pytest.approx(0.0)

    def test_fixes_beyond_either_terminus_do_not_count(self):
        # A bus running past the end of the published path is longer, not wrong.
        line = self.path()
        lat = np.array([28.50, 28.55, 28.65, 28.80, 28.90])
        n, _median, _p90, _within = route_shapes.fit(line, np.full(5, 77.2), lat)
        assert n == 1

    def test_too_few_fixes_in_the_extent_returns_no_verdict(self):
        line = self.path()
        n, median, p90, within = route_shapes.fit(line, np.array([77.2]), np.array([28.65]))
        assert n == 1
        assert np.isnan(median) and np.isnan(p90) and np.isnan(within)

    def test_no_fixes_at_all_returns_no_verdict(self):
        n, median, _p90, _within = route_shapes.fit(self.path(), np.empty(0), np.empty(0))
        assert n == 0
        assert np.isnan(median)


class TestToMetres:
    def test_a_tenth_of_a_degree_of_latitude_is_about_eleven_kilometres(self):
        line = route_shapes.to_metres(LineString([(77.2, 28.6), (77.2, 28.7)]))
        assert line.length == pytest.approx(11_100, rel=0.02)

    def test_the_result_is_in_metres_not_degrees(self):
        line = route_shapes.to_metres(LineString([(77.2, 28.6), (77.3, 28.6)]))
        assert line.length > 1_000
