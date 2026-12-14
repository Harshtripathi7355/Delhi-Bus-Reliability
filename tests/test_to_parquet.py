import gzip

import pyarrow.parquet as pq

from ingest.to_parquet import convert_hour
from tests.test_recorder import make_feed


def test_convert_hour_and_skip_when_unchanged(tmp_path):
    hour = tmp_path / "raw" / "date=2026-12-14" / "hour=09"
    hour.mkdir(parents=True)
    for ts in (100, 125):
        (hour / f"feed_{ts}.pb.gz").write_bytes(gzip.compress(make_feed(ts, n=3)))
    (hour / "feed_150.pb.gz").write_bytes(gzip.compress(b"not a protobuf at all"))
    out_root = tmp_path / "bronze"

    assert convert_hour(hour, out_root) == 6  # corrupt file skipped, not fatal
    out = out_root / "date=2026-12-14" / "hour=09" / "positions.parquet"
    t = pq.read_table(out)
    assert sorted(t.column("feed_ts").to_pylist()) == [100] * 3 + [125] * 3
    assert t.column("vehicle_id").to_pylist() == sorted(t.column("vehicle_id").to_pylist())
    assert convert_hour(hour, out_root) is None  # nothing new -> skipped

    (hour / "feed_175.pb.gz").write_bytes(gzip.compress(make_feed(175, n=1)))
    assert convert_hour(hour, out_root) == 7
