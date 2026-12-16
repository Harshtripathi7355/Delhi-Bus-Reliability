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
