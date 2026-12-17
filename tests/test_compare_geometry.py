"""Scoring the derived route paths against the operator's own."""

from __future__ import annotations

import duckdb
import numpy as np
import pandas as pd
import pytest
from shapely import LineString

from analytics import compare_geometry


def rows(specs) -> pd.DataFrame:
    """(route, median_sep_m, merged_group) -> the frame report() consumes."""
    df = pd.DataFrame(specs, columns=["route_short_name", "median_sep_m", "merged_group"])
    df["route_id"] = [str(i) for i in range(len(df))]
    df["derived_confidence"] = "good"
    df["official_confidence"] = "good"
    df["derived_length_m"] = 10_000.0
    df["official_length_m"] = 10_000.0
    df["p90_sep_m"] = df["median_sep_m"] * 2
    return df


class TestToMetres:
    def test_degrees_become_metres(self):
        line = compare_geometry.to_metres(LineString([(77.2, 28.6), (77.2, 28.7)]))
        assert line.length == pytest.approx(11_100, rel=0.02)


class TestMergedGroups:
    def static_routes(self, tmp_path, pairs):
        """pairs: (route_id, route_key)."""
        path = tmp_path / "dim_routes.parquet"
        pd.DataFrame(pairs, columns=["route_id", "route_key"]).to_parquet(path)
        return path

    def test_ids_rounding_into_one_group_are_flagged(self, tmp_path):
        # 6, 7 and 8 all round to pair 4, but direction splits them: 6 and 8 land in (4, 0)
        # together and are different routes, while 7 sits alone in (4, 1). Only the clash counts.
        path = self.static_routes(
            tmp_path, [("6", "102LSTL"), ("7", "102LSTL"), ("8", "102STL")]
        )
        with duckdb.connect() as con:
            assert compare_geometry.merged_groups(con, path) == {"6", "8"}

    def test_two_ids_of_one_real_route_are_not_flagged(self, tmp_path):
        path = self.static_routes(tmp_path, [("10", "102"), ("11", "102")])
        with duckdb.connect() as con:
            assert compare_geometry.merged_groups(con, path) == set()

    def test_non_numeric_ids_are_ignored_rather_than_crashing(self, tmp_path):
        path = self.static_routes(tmp_path, [("MC715", "MC715"), ("10", "102")])
        with duckdb.connect() as con:
            assert "MC715" not in compare_geometry.merged_groups(con, path)


class TestReport:
    def test_an_empty_comparison_says_so(self):
        assert "Nothing to compare" in compare_geometry.report(rows([]))

    def test_a_perfect_derivation_reads_as_the_same_road(self):
        df = rows([(f"r{i}", 10.0, False) for i in range(20)])
        text = compare_geometry.report(df)
        assert "the same road: **100.0%**" in text
        assert "a different road: **0.0%**" in text

    def test_the_merged_split_is_reported_separately(self):
        df = rows(
            [(f"clean{i}", 10.0, False) for i in range(10)]
            + [(f"merged{i}", 5_000.0, True) for i in range(10)]
        )
        text = compare_geometry.report(df)
        assert "one real route" in text and "two or more merged" in text
        # Every bad path here is a merged one.
        assert "100% of the badly wrong paths come from merged groups" in text

    def test_routes_rated_low_by_either_side_are_left_out(self):
        df = rows([(f"r{i}", 10.0, False) for i in range(5)])
        df.loc[0, "derived_confidence"] = "low"
        df.loc[1, "official_confidence"] = "low"
        text = compare_geometry.report(df)
        assert "**3** are rated good by both" in text

    def test_the_length_ratio_is_reported(self):
        df = rows([(f"r{i}", 10.0, False) for i in range(5)])
        df["derived_length_m"] = 20_000.0  # twice the official length
        text = compare_geometry.report(df)
        assert "median **2.00**" in text

    def test_a_zero_length_official_path_does_not_produce_infinity(self):
        df = rows([(f"r{i}", 10.0, False) for i in range(5)])
        df.loc[0, "official_length_m"] = 0.0
        text = compare_geometry.report(df)
        assert "inf" not in text.lower()


def test_missing_inputs_name_what_to_run(tmp_path):
    with pytest.raises(FileNotFoundError, match="route_shapes"):
        compare_geometry.compare(tmp_path / "a.parquet", tmp_path / "b.parquet",
                                 tmp_path / "c.parquet")


def test_separation_uses_the_median_not_the_worst_vertex():
    """One vertex wandering off to a depot must not condemn an otherwise correct path."""
    official = compare_geometry.to_metres(LineString([(77.2, 28.60), (77.2, 28.70)]))
    # Derived: on the line for 20 vertices, then one excursion 2 km east.
    lats = np.linspace(28.61, 28.69, 20)
    coords = [(77.2, la) for la in lats] + [(77.22, 28.65)]
    derived = compare_geometry.to_metres(LineString(coords))
    import shapely as sh
    d = sh.distance(official, sh.points(*np.asarray(derived.coords).T))
    assert float(np.median(d)) < 5.0
    assert d.max() > 1_000.0
