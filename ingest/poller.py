"""Live poller: GTFS-RT feed -> raw archive (.pb.gz) + Kafka topic vehicle_positions.raw.

Same polling loop as the recorder (timeouts, backoff, skip unchanged feed header,
heartbeat); every new snapshot is also decoded and produced to Kafka, keyed by vehicle_id.

    python -m ingest.poller                     # needs Redpanda up (docker compose up -d)
    python -m ingest.poller --max-polls 3
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
from pathlib import Path

from dotenv import load_dotenv

from ingest import metrics
from ingest.feed import FeedConfig
from ingest.messages import vehicle_records
from ingest.producer import PositionProducer
from ingest.recorder import Recorder

log = logging.getLogger("poller")


def make_sink(producer: PositionProducer):
    def sink(msg, path: Path) -> None:
        n = producer.send(vehicle_records(msg, raw_ref=path.as_posix()))
        pending = producer.flush(10)
        metrics.RECORDS.inc(n)
        log.info("produced %d records (pending=%d, failed_total=%d)", n, pending, producer.failed)

    return sink


def main(argv: list[str] | None = None) -> None:
    load_dotenv()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--raw-dir", default=os.environ.get("POLLER_RAW_DIR", "data/raw_poller"))
    ap.add_argument("--interval", type=float, default=float(os.environ.get("POLL_INTERVAL_S", 15)))
    ap.add_argument("--max-polls", type=int, default=None)
    ap.add_argument("--bootstrap", default=None)
    ap.add_argument("--metrics-port", type=int, default=None,
                    help="serve Prometheus metrics on this port")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if args.metrics_port:
        metrics.serve(args.metrics_port)
    producer = PositionProducer(args.bootstrap)
    rec = Recorder(FeedConfig.from_env(), Path(args.raw_dir), args.interval,
                   on_snapshot=make_sink(producer))
    signal.signal(signal.SIGINT, rec.stop)
    signal.signal(signal.SIGTERM, rec.stop)
    try:
        rec.run(max_polls=args.max_polls)
    finally:
        producer.flush(30)


if __name__ == "__main__":
    main()
