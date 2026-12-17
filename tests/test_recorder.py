import gzip
from pathlib import Path

import pytest
from google.transit import gtfs_realtime_pb2

from ingest.feed import FeedError, decode
from ingest.recorder import backoff_s, snapshot_path, write_snapshot


def make_feed(ts: int, n: int = 2) -> bytes:
    msg = gtfs_realtime_pb2.FeedMessage()
    msg.header.gtfs_realtime_version = "2.0"
    msg.header.timestamp = ts
    for i in range(n):
        e = msg.entity.add()
        e.id = f"BUS{i}"
        e.vehicle.vehicle.id = f"BUS{i}"
        e.vehicle.position.latitude = 28.6
        e.vehicle.position.longitude = 77.2
        e.vehicle.timestamp = ts - 5
    return msg.SerializeToString()


def test_snapshot_path_is_utc_partitioned():
    # 2026-12-14 09:37:04 UTC (15:07 IST): partition must use UTC, not local time
    p = snapshot_path(Path("raw"), 1797241024)
    assert p.as_posix() == "raw/date=2026-12-14/hour=09/feed_1797241024.pb.gz"


def test_write_snapshot_roundtrip(tmp_path):
    raw = make_feed(1797241024, n=3)
    path = write_snapshot(tmp_path, 1797241024, raw)
    assert path.exists() and not list(tmp_path.rglob("*.tmp"))
    msg = decode(gzip.decompress(path.read_bytes()))
    assert msg.header.timestamp == 1797241024 and len(msg.entity) == 3


def test_decode_rejects_html():
    with pytest.raises(FeedError):
        decode(b"<!doctype html><html><body>Delhi Transport Stack</body></html>")


@pytest.mark.parametrize("failures,expected", [(0, 0), (1, 5), (2, 10), (3, 20), (20, 300)])
def test_backoff(failures, expected):
    assert backoff_s(failures) == expected


# --- failures that outlive the next success -------------------------------------------------


class TestErrorRecord:
    def recorder(self, tmp_path):
        from ingest.feed import FeedConfig
        from ingest.recorder import Recorder

        cfg = FeedConfig(url="https://example.invalid/feed.pb", api_key="not-a-real-key")
        return Recorder(cfg=cfg, on_snapshot=None, raw_dir=tmp_path, interval_s=1)

    def test_a_failure_is_appended_to_the_error_log(self, tmp_path):
        import json

        rec = self.recorder(tmp_path)
        rec.failures = 1
        rec.record_error(ValueError("feed gave 503"))
        lines = (tmp_path / "_errors.jsonl").read_text(encoding="utf-8").strip().split("\n")
        assert len(lines) == 1
        entry = json.loads(lines[0])
        assert entry["kind"] == "ValueError"
        assert entry["error"] == "feed gave 503"
        assert entry["consecutive"] == 1

    def test_failures_accumulate_rather_than_overwrite(self, tmp_path):
        rec = self.recorder(tmp_path)
        rec.record_error(ValueError("one"))
        rec.record_error(ValueError("two"))
        lines = (tmp_path / "_errors.jsonl").read_text(encoding="utf-8").strip().split("\n")
        assert len(lines) == 2

    def test_a_long_error_is_truncated(self, tmp_path):
        rec = self.recorder(tmp_path)
        rec.record_error(ValueError("x" * 1000))
        assert len(rec.last_error["error"]) == 300

    def test_the_last_error_survives_a_later_success(self, tmp_path):
        """The bug this fixes: the heartbeat is rewritten every poll, so an error vanished."""
        import json

        rec = self.recorder(tmp_path)
        rec.record_error(ValueError("transient"))
        rec.heartbeat("ok")
        hb = json.loads((tmp_path / "_heartbeat.json").read_text(encoding="utf-8"))
        assert hb["status"] == "ok"
        assert hb["last_error"]["error"] == "transient"

    def test_a_clean_run_carries_no_last_error(self, tmp_path):
        import json

        rec = self.recorder(tmp_path)
        rec.heartbeat("ok")
        hb = json.loads((tmp_path / "_heartbeat.json").read_text(encoding="utf-8"))
        assert "last_error" not in hb

    def test_the_current_error_is_not_duplicated_by_the_carried_one(self, tmp_path):
        import json

        rec = self.recorder(tmp_path)
        rec.record_error(ValueError("boom"))
        rec.heartbeat("error", error="boom")
        hb = json.loads((tmp_path / "_heartbeat.json").read_text(encoding="utf-8"))
        assert hb["error"] == "boom"
        assert "last_error" not in hb
