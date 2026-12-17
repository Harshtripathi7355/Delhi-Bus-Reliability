from datetime import date

import pandas as pd
import pytest

from analytics.weekly_report import MIN_HEADWAYS, movers, report


def waits(rows):
    """(route_id, gaps, wait_min). The route's printed name is derived from the id."""
    df = pd.DataFrame(rows, columns=["route_id", "gaps", "wait_min"])
    df["route"] = [f"{r}UP" for r in df["route_id"]]
    return df[["route_id", "route", "gaps", "wait_min"]]


def test_movers_shows_the_best_and_worst_changes():
    now = waits([[1, 500, 10.0], [2, 500, 20.0], [3, 500, 15.0]])
    before = waits([[1, 500, 14.0], [2, 500, 16.0], [3, 500, 15.0]])
    out = movers(now, before, n=1)
    assert out["route_id"].tolist() == [1, 2]            # biggest fall, then biggest rise
    assert out["change_min"].tolist() == [-4.0, 4.0]


def test_a_route_measured_in_only_one_window_is_not_compared():
    now = waits([[1, 500, 10.0], [9, 500, 30.0]])
    before = waits([[1, 500, 12.0]])
    assert movers(now, before)["route_id"].tolist() == [1]


def test_the_previous_window_does_not_bring_its_own_name_column():
    # Both frames carry `route`; merging them without dropping one leaves route/route_prev and
    # the report then has no plain `route` to print.
    now = waits([[1, 500, 10.0]])
    before = waits([[1, 500, 12.0]])
    out = movers(now, before)
    assert "route" in out.columns
    assert "route_prev" not in out.columns


@pytest.mark.parametrize("missing", ["now", "before"])
def test_nothing_to_compare_against_gives_no_movers(missing):
    full = waits([[1, 500, 10.0]])
    empty = waits([])
    assert movers(empty if missing == "now" else full,
                  empty if missing == "before" else full).empty


def test_the_report_leads_with_how_little_was_recorded():
    cov = pd.DataFrame([{"service_date": "2026-12-14", "hours_recorded": 12, "crossings": 100}])
    head = pd.Series({"points": 10, "even_floor_min": 10.0, "awt_min": 16.0,
                      "unevenness": 1.6, "pct_wait_over_gap": 20.0})
    text = report(cov, head, pd.DataFrame(), pd.DataFrame(),
                  date(2026, 12, 11), date(2026, 12, 17),
                  date(2026, 12, 4), date(2026, 12, 10))
    assert "12 hours of feed across 1 service day." in text
    assert "A full week would be 168" in text
    # The index position matters: coverage comes before any reliability number.
    assert text.index("hours of feed") < text.index("Unevenness")


def test_an_empty_window_reports_nothing_rather_than_zeroes():
    text = report(pd.DataFrame(), pd.Series(dtype=float), pd.DataFrame(), pd.DataFrame(),
                  date(2026, 12, 11), date(2026, 12, 17),
                  date(2026, 12, 4), date(2026, 12, 10))
    assert "Nothing was recorded" in text
    assert "Unevenness" not in text


def test_the_no_comparison_case_says_why():
    cov = pd.DataFrame([{"service_date": "2026-12-14", "hours_recorded": 12, "crossings": 100}])
    head = pd.Series({"points": 10, "even_floor_min": 10.0, "awt_min": 16.0,
                      "unevenness": 1.6, "pct_wait_over_gap": 20.0})
    text = report(cov, head, pd.DataFrame(), pd.DataFrame(),
                  date(2026, 12, 11), date(2026, 12, 17),
                  date(2026, 12, 4), date(2026, 12, 10))
    assert f"at least {MIN_HEADWAYS} measured gaps" in text


def test_the_report_prints_the_route_name_not_its_id():
    """The whole point of the static feed: a reader sees 641UP, not 641."""
    now = waits([[641, 500, 10.0]])
    before = waits([[641, 500, 20.0]])
    cov = pd.DataFrame(
        [{"service_date": "2026-12-17", "hours_recorded": 6, "crossings": 1_000}]
    )
    head = pd.Series({
        "awt_min": 10.0, "even_floor_min": 5.0, "unevenness": 2.0,
        "pct_wait_over_gap": 20.0, "points": 100,
    })
    text = report(
        cov, head, pd.DataFrame(), movers(now, before),
        date(2026, 12, 11), date(2026, 12, 17), date(2026, 12, 4), date(2026, 12, 10),
    )
    assert "641UP" in text
