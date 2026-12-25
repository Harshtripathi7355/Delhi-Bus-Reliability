"""The app must at least render without raising. Skipped when there is no warehouse yet."""

from pathlib import Path

import pytest

pytest.importorskip("streamlit.testing.v1")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(Path(__file__).resolve().parent.parent / "app" / "streamlit_app.py")
# Importing the app module would run the whole Streamlit script at collection time.
WAREHOUSE = Path(__file__).resolve().parent.parent / "data" / "warehouse.duckdb"
needs_warehouse = pytest.mark.skipif(not WAREHOUSE.exists(), reason="no warehouse built")


@needs_warehouse
def test_app_renders_without_exception():
    at = AppTest.from_file(APP, default_timeout=120).run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("Delhi Bus Reliability" in t.value for t in at.title)
    # The four headline metrics at the top.
    assert len(at.metric) >= 4


@needs_warehouse
def test_app_switches_route():
    at = AppTest.from_file(APP, default_timeout=120).run()
    assert at.selectbox, "expected a route picker"
    options = at.selectbox[0].options
    assert len(options) > 1
    at.selectbox[0].set_value(options[1]).run()
    assert not at.exception, [e.value for e in at.exception]


def test_path_setup_comes_before_the_project_imports():
    """`streamlit run app/streamlit_app.py` puts app/ on sys.path, not the project root.

    So `from analytics import coverage` only resolves after ROOT is inserted. It was written
    above that insert once, and the app died on launch with ModuleNotFoundError while every
    test here still passed -- pytest puts the root on sys.path itself, so AppTest never saw it.
    This checks the order in the source, which is the thing that actually differs.
    """
    lines = Path(APP).read_text(encoding="utf-8").splitlines()
    insert = next(i for i, ln in enumerate(lines) if "sys.path.insert" in ln)
    for first_party in ("from analytics import", "from app import"):
        at = next(i for i, ln in enumerate(lines) if ln.startswith(first_party))
        assert at > insert, f"{first_party!r} is imported before sys.path is set up"


@needs_warehouse
def test_route_band_has_one_row_per_route_and_band():
    """The report card and the leaderboard mean a band, not a band on one day.

    mart_route_reliability is per service day, so reading it directly showed a route several
    times on the report card and ranked route-days on the leaderboard.
    """
    import duckdb

    from analytics import coverage
    from app.streamlit_app import ROUTE_BAND_SQL

    con = duckdb.connect()
    con.execute(f"ATTACH '{WAREHOUSE.as_posix()}' AS w (READ_ONLY)")
    for table in ("mart_route_reliability", "stg_crossings"):
        con.execute(f"CREATE VIEW {table} AS SELECT * FROM w.main.{table}")
    coverage.prepare(con)
    con.execute(ROUTE_BAND_SQL)

    dupes = con.execute(
        "SELECT count(*) FROM (SELECT route_id, time_band FROM route_band "
        "GROUP BY 1, 2 HAVING count(*) > 1)"
    ).fetchone()[0]
    assert dupes == 0

    rows, days = con.execute(
        "SELECT count(*), max(days) FROM route_band"
    ).fetchone()
    assert rows > 0
    assert days > 1, "the rollup should span more than one service day"

    # Every rate stays inside its range after the weighting.
    bad = con.execute(
        "SELECT count(*) FROM route_band WHERE bunching_pct < 0 OR bunching_pct > 100 "
        "OR gap_pct < 0 OR gap_pct > 100 OR reliability_score < 0 OR reliability_score > 100"
    ).fetchone()[0]
    assert bad == 0
