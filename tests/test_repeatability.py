"""The check on whether a route's reliability is a property of the route."""

from __future__ import annotations

import pandas as pd
import pytest

from analytics import repeatability


def cells(rows) -> pd.DataFrame:
    """(service_date, route_id, route_short_name, time_band, awt_min, headways)."""
    df = pd.DataFrame(
        rows,
        columns=["service_date", "route_id", "route_short_name", "time_band", "awt_min",
                 "headways"],
    )
    df["typical_headway_min"] = 10.0
    df["bunching_pct"] = 10.0
    return df


class TestCoverage:
    def test_a_route_seen_on_two_days_counts_as_two(self):
        df = cells([
            ("2026-12-14", "641", "641UP", "pm_peak", 10.0, 100),
            ("2026-12-17", "641", "641UP", "pm_peak", 12.0, 100),
        ])
        cov = repeatability.coverage(df)
        assert cov.loc[cov.days == 2, "cells"].sum() == 1

    def test_the_same_route_in_two_bands_is_two_cells(self):
        df = cells([
            ("2026-12-14", "641", "641UP", "pm_peak", 10.0, 100),
            ("2026-12-14", "641", "641UP", "night", 20.0, 100),
        ])
        cov = repeatability.coverage(df)
        assert cov["cells"].sum() == 2
        assert set(cov["days"]) == {1}

    def test_bands_come_back_in_the_order_of_the_day(self):
        df = cells([
            ("2026-12-14", "1", "a", "night", 1.0, 100),
            ("2026-12-14", "2", "b", "early", 1.0, 100),
            ("2026-12-14", "3", "c", "pm_peak", 1.0, 100),
        ])
        assert list(repeatability.coverage(df)["time_band"]) == ["early", "pm_peak", "night"]


class TestSpread:
    def test_a_route_seen_once_is_not_compared(self):
        df = cells([("2026-12-14", "641", "641UP", "pm_peak", 10.0, 100)])
        assert repeatability.spread(df).empty

    def test_the_spread_is_the_range_over_the_mean(self):
        # 9 and 11 around a mean of 10 is a range of 2, so 20%.
        df = cells([
            ("2026-12-14", "641", "641UP", "pm_peak", 9.0, 100),
            ("2026-12-17", "641", "641UP", "pm_peak", 11.0, 100),
        ])
        row = repeatability.spread(df).iloc[0]
        assert row.days == 2
        assert row.rel_range == pytest.approx(20.0)

    def test_an_identical_route_on_two_days_has_no_spread(self):
        df = cells([
            ("2026-12-14", "641", "641UP", "pm_peak", 10.0, 100),
            ("2026-12-17", "641", "641UP", "pm_peak", 10.0, 100),
        ])
        assert repeatability.spread(df).iloc[0].rel_range == pytest.approx(0.0)

    def test_the_worst_cell_comes_first(self):
        df = cells([
            ("2026-12-14", "1", "steady", "pm_peak", 10.0, 100),
            ("2026-12-17", "1", "steady", "pm_peak", 10.5, 100),
            ("2026-12-14", "2", "wild", "pm_peak", 5.0, 100),
            ("2026-12-17", "2", "wild", "pm_peak", 25.0, 100),
        ])
        assert repeatability.spread(df).iloc[0].route_short_name == "wild"

    def test_headways_are_summed_across_the_days_compared(self):
        df = cells([
            ("2026-12-14", "641", "641UP", "pm_peak", 10.0, 100),
            ("2026-12-17", "641", "641UP", "pm_peak", 10.0, 250),
        ])
        assert repeatability.spread(df).iloc[0].headways == 350


class TestRankStability:
    def pair_of_days(self, second_day_awt):
        rows = []
        for i, awt in enumerate(range(5, 25)):
            rows.append(("2026-12-14", str(i), f"r{i}", "pm_peak", float(awt), 100))
        for i, awt in enumerate(second_day_awt):
            rows.append(("2026-12-17", str(i), f"r{i}", "pm_peak", float(awt), 100))
        return cells(rows)

    def test_an_identical_ranking_correlates_perfectly(self):
        df = self.pair_of_days(list(range(5, 25)))
        assert repeatability.rank_stability(df).iloc[0].spearman == pytest.approx(1.0)

    def test_a_reversed_ranking_correlates_minus_one(self):
        df = self.pair_of_days(list(range(24, 4, -1)))
        assert repeatability.rank_stability(df).iloc[0].spearman == pytest.approx(-1.0)

    def test_a_shifted_ranking_still_correlates_perfectly(self):
        # Every route 10 minutes worse is the same ordering. Spearman is the right measure
        # precisely because a day that was bad for everyone does not break it.
        df = self.pair_of_days([a + 10 for a in range(5, 25)])
        assert repeatability.rank_stability(df).iloc[0].spearman == pytest.approx(1.0)

    def test_too_few_shared_routes_is_not_correlated_at_all(self):
        df = cells([
            ("2026-12-14", "1", "a", "pm_peak", 10.0, 100),
            ("2026-12-17", "1", "a", "pm_peak", 12.0, 100),
        ])
        assert repeatability.rank_stability(df).empty

    def test_one_day_alone_yields_no_pairs(self):
        rows = [("2026-12-14", str(i), f"r{i}", "pm_peak", float(i), 100) for i in range(30)]
        assert repeatability.rank_stability(cells(rows)).empty

    def test_bands_are_correlated_separately(self):
        rows = []
        for band in ("pm_peak", "night"):
            for day in ("2026-12-14", "2026-12-17"):
                for i in range(20):
                    rows.append((day, f"{band}{i}", f"r{i}", band, float(i), 100))
        out = repeatability.rank_stability(cells(rows))
        assert set(out["time_band"]) == {"pm_peak", "night"}
        assert len(out) == 2


class TestReport:
    def test_no_data_says_so_rather_than_inventing_a_verdict(self):
        empty = repeatability.coverage(cells([]))
        text = repeatability.report(empty, cells([]), pd.DataFrame(), 50)
        assert "No cell clears the threshold" in text

    def test_a_single_day_refuses_to_draw_a_conclusion(self):
        df = cells([("2026-12-14", str(i), f"r{i}", "pm_peak", float(i), 100) for i in range(5)])
        text = repeatability.report(
            repeatability.coverage(df), repeatability.spread(df),
            repeatability.rank_stability(df), 50,
        )
        assert "No route has been seen twice" in text
        assert "Keep recording" in text

    def test_a_holding_ranking_is_reported_as_holding(self):
        rows = []
        for day in ("2026-12-14", "2026-12-17"):
            for i in range(20):
                rows.append((day, str(i), f"r{i}", "pm_peak", float(i + 5), 100))
        df = cells(rows)
        text = repeatability.report(
            repeatability.coverage(df), repeatability.spread(df),
            repeatability.rank_stability(df), 50,
        )
        assert "The ranking largely holds" in text

    def test_a_broken_ranking_is_called_broken(self):
        rows = [("2026-12-14", str(i), f"r{i}", "pm_peak", float(i + 5), 100) for i in range(20)]
        # Second day: shuffled so the order carries almost nothing over.
        shuffled = [7, 3, 19, 11, 0, 15, 8, 1, 17, 4, 12, 6, 18, 2, 10, 14, 5, 16, 9, 13]
        rows += [
            ("2026-12-17", str(i), f"r{i}", "pm_peak", float(shuffled[i] + 5), 100)
            for i in range(20)
        ]
        df = cells(rows)
        text = repeatability.report(
            repeatability.coverage(df), repeatability.spread(df),
            repeatability.rank_stability(df), 50,
        )
        assert "does not hold" in text or "partly holds" in text

    def test_the_threshold_is_stated_in_the_report(self):
        df = cells([("2026-12-14", "1", "a", "pm_peak", 10.0, 100)])
        text = repeatability.report(
            repeatability.coverage(df), repeatability.spread(df),
            repeatability.rank_stability(df), 77,
        )
        assert "77 headways" in text


def test_a_missing_warehouse_is_a_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="run_dbt"):
        repeatability.connect(tmp_path / "nope.duckdb")
