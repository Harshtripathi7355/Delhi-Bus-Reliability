"""Batch-convert raw snapshots into bronze Parquet, one file per UTC hour.

    data/raw/date=D/hour=H/feed_*.pb.gz  ->  data/bronze/date=D/hour=H/positions.parquet

An hour is rebuilt only if it has more snapshots than its Parquet file recorded, so the
command is cheap to re-run while the recorder is still writing. Works one hour at a
time (~140 snapshots, ~0.5M rows) to keep memory small.

    python -m ingest.to_parquet
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from ingest.feed import decode
from ingest.messages import vehicle_records
from ingest.snapshots import read_snapshot, snapshot_ts

log = logging.getLogger("to_parquet")

SCHEMA = pa.schema(
    [
        ("schema_version", pa.int16()),
        ("feed_ts", pa.int64()),
        ("ingest_ts_ms", pa.int64()),
        ("entity_id", pa.string()),
        ("vehicle_id", pa.string()),
        ("label", pa.string()),
        ("trip_id", pa.string()),
        ("route_id", pa.string()),
        ("start_date", pa.string()),
        ("start_time", pa.string()),
        ("schedule_relationship", pa.string()),
        ("lat", pa.float64()),
        ("lon", pa.float64()),
        ("speed_mps", pa.float32()),
        ("bearing", pa.float32()),
        ("vehicle_ts", pa.int64()),
        ("raw_ref", pa.string()),
    ]
)


def convert_hour(hour_dir: Path, out_root: Path, force: bool = False) -> int | None:
    files = sorted(hour_dir.glob("feed_*.pb*"), key=snapshot_ts)
    out = out_root / hour_dir.parent.name / hour_dir.name / "positions.parquet"
    if out.exists() and not force:
        meta = pq.read_metadata(out).metadata or {}
        if int(meta.get(b"n_snapshots", b"0")) >= len(files):
            return None
    rows: list[dict] = []
    for f in files:
        try:
            msg = decode(read_snapshot(f))
        except Exception as exc:  # a corrupt snapshot must not kill the batch
            log.warning("skip %s: %s", f, exc)
            continue
        # ingest_ts unknown for archived files: use the feed timestamp
        rows.extend(vehicle_records(msg, raw_ref=f.name, ingest_ts=float(msg.header.timestamp)))
    # Sorting by vehicle then time roughly halves the file (zstd sees runs of similar values).
    table = (
        pa.Table.from_pylist(rows, schema=SCHEMA)
        .sort_by([("vehicle_id", "ascending"), ("feed_ts", "ascending")])
        .replace_schema_metadata({"n_snapshots": str(len(files))})
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    pq.write_table(table, tmp, compression="zstd", compression_level=9)
    tmp.replace(out)
    return table.num_rows


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--raw-dir", default="data/raw")
    ap.add_argument("--out-dir", default="data/bronze")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    for hour_dir in sorted(Path(args.raw_dir).glob("date=*/hour=*")):
        n = convert_hour(hour_dir, Path(args.out_dir), args.force)
        if n is not None:
            log.info("%s/%s -> %d rows", hour_dir.parent.name, hour_dir.name, n)


if __name__ == "__main__":
    main()
