"""Helpers for raw snapshot files (feed_<ts>.pb[.gz]). No Kafka dependency on purpose:
the recorder and the Parquet converter must run on a box without confluent-kafka."""

from __future__ import annotations

import gzip
import re
from pathlib import Path

_TS = re.compile(r"feed_(\d+)\.pb(\.gz)?$")


def list_snapshots(raw_dir: Path, date: str | None = None, hours: str | None = None) -> list[Path]:
    pattern = f"date={date or '*'}/hour=*/feed_*.pb*"
    files = [p for p in raw_dir.glob(pattern) if _TS.search(p.name)]
    if hours:
        lo, _, hi = hours.partition("-")
        lo_i, hi_i = int(lo), int(hi or lo)
        files = [p for p in files if lo_i <= int(p.parent.name.split("=")[1]) <= hi_i]
    return sorted(files, key=snapshot_ts)


def snapshot_ts(path: Path) -> int:
    m = _TS.search(path.name)
    if not m:
        raise ValueError(f"not a snapshot file: {path}")
    return int(m.group(1))


def read_snapshot(path: Path) -> bytes:
    data = path.read_bytes()
    return gzip.decompress(data) if path.suffix == ".gz" else data
