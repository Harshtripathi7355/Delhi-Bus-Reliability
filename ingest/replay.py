"""Replay recorded snapshots into Kafka at N x real time.

Snapshots are sent in feed-timestamp order; the gap between two snapshots is the
original gap divided by --speed. --speed 0 means "as fast as possible" (load tests).

    python -m ingest.replay --speed 10
    python -m ingest.replay --date 2026-12-14 --hours 09-11 --speed 50 --max-files 100
"""

from __future__ import annotations

import argparse
import gzip
import logging
import re
import time
from collections.abc import Iterator
from pathlib import Path

from dotenv import load_dotenv

from ingest.feed import decode
from ingest.messages import vehicle_records
from ingest.producer import PositionProducer

log = logging.getLogger("replay")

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


def schedule(files: list[Path], speed: float) -> Iterator[tuple[float, Path]]:
    """Yield (seconds to wait before sending, file)."""
    prev: int | None = None
    for f in files:
        ts = snapshot_ts(f)
        wait = 0.0 if prev is None or speed <= 0 else max(0.0, (ts - prev) / speed)
        prev = ts
        yield wait, f


def main(argv: list[str] | None = None) -> None:
    load_dotenv()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--raw-dir", default="data/raw")
    ap.add_argument("--date", default=None, help="YYYY-MM-DD (UTC partition)")
    ap.add_argument("--hours", default=None, help="e.g. 09 or 09-11 (UTC)")
    ap.add_argument("--speed", type=float, default=10.0)
    ap.add_argument("--max-files", type=int, default=None)
    ap.add_argument("--bootstrap", default=None)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    files = list_snapshots(Path(args.raw_dir), args.date, args.hours)[: args.max_files]
    if not files:
        raise SystemExit(f"no snapshots under {args.raw_dir}")
    log.info("replaying %d snapshots at %sx", len(files), args.speed or "max")
    producer = PositionProducer(args.bootstrap)
    t0, sent = time.monotonic(), 0
    for wait, f in schedule(files, args.speed):
        if wait:
            time.sleep(wait)
        sent += producer.send(vehicle_records(decode(read_snapshot(f)), raw_ref=f.as_posix()))
    pending = producer.flush(60)
    el = time.monotonic() - t0
    log.info("sent %d records from %d snapshots in %.1fs (%.0f rec/s), pending=%d failed=%d",
             sent, len(files), el, sent / el if el else 0, pending, producer.failed)


if __name__ == "__main__":
    main()
