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
