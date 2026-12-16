import io
import zipfile

import pytest

from ingest.fetch_static import REQUIRED, StaticFeedError, check_zip, main, static_url


def write_zip(path, names, payload=b"a,b\n1,2\n"):
    with zipfile.ZipFile(path, "w") as zf:
        for n in names:
            zf.writestr(n, payload)
    return path


def test_a_complete_gtfs_zip_passes(tmp_path):
    z = write_zip(tmp_path / "gtfs.zip", [*REQUIRED, "shapes.txt"])
    assert "shapes.txt" in check_zip(z)


def test_a_zip_missing_stop_times_is_rejected(tmp_path):
    z = write_zip(tmp_path / "gtfs.zip", [n for n in REQUIRED if n != "stop_times.txt"])
    with pytest.raises(StaticFeedError, match="stop_times.txt"):
        check_zip(z)


def test_an_html_error_page_saved_as_a_zip_is_rejected(tmp_path):
    # This is the failure that actually happens: the portal answers with a login page and 200 OK.
    z = tmp_path / "gtfs.zip"
    z.write_bytes(b"<!DOCTYPE html><html><body>Unauthorized</body></html>")
    with pytest.raises(StaticFeedError, match="not a zip"):
        check_zip(z)


def test_files_in_a_subdirectory_still_count(tmp_path):
    # Some publishers zip the folder rather than its contents.
    z = write_zip(tmp_path / "gtfs.zip", [f"delhi/{n}" for n in REQUIRED])
    assert check_zip(z)


def test_no_url_configured_is_not_a_failure(monkeypatch, caplog):
    monkeypatch.setenv("DTS_STATIC_URL", "")
    assert main([]) == 0
    assert "no static GTFS URL configured" in caplog.text


def test_no_url_configured_fails_when_required(monkeypatch):
    monkeypatch.setenv("DTS_STATIC_URL", "")
    assert main(["--require"]) == 1


def test_static_url_reads_the_environment(monkeypatch):
    monkeypatch.setenv("DTS_STATIC_URL", "  https://example.test/gtfs.zip  ")
    assert static_url() == "https://example.test/gtfs.zip"
    monkeypatch.setenv("DTS_STATIC_URL", "   ")
    assert static_url() is None


def test_a_download_is_checked_before_it_is_kept(tmp_path, monkeypatch):
    import httpx

    from ingest import fetch_static

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for n in REQUIRED:
            zf.writestr(n, "x")
    body = buf.getvalue()

    def transport(request):
        assert request.headers["x-api-key"] == "k"
        return httpx.Response(200, content=body)

    monkeypatch.setattr(
        fetch_static.httpx, "stream",
        lambda *a, **kw: httpx.Client(transport=httpx.MockTransport(transport)).stream(*a, **kw),
    )
    out = fetch_static.fetch("https://example.test/gtfs.zip", "k", tmp_path)
    assert out.exists() and out.suffix == ".zip"
    # Nothing half-written is left behind.
    assert not list(tmp_path.glob("*.part"))


def test_a_bad_download_leaves_nothing_behind(tmp_path, monkeypatch):
    import httpx

    from ingest import fetch_static

    def transport(request):
        return httpx.Response(200, content=b"<html>nope</html>")

    monkeypatch.setattr(
        fetch_static.httpx, "stream",
        lambda *a, **kw: httpx.Client(transport=httpx.MockTransport(transport)).stream(*a, **kw),
    )
    with pytest.raises(StaticFeedError):
        fetch_static.fetch("https://example.test/gtfs.zip", None, tmp_path)
    assert list(tmp_path.iterdir()) == []
