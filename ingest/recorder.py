"""Record raw GTFS-RT snapshots to disk, for profiling and later replay.

Layout:  <raw_dir>/date=YYYY-MM-DD/hour=HH/feed_<feed_ts>.pb.gz   (date/hour in UTC,
taken from the feed header timestamp). A snapshot whose header timestamp equals the
previous one is skipped: the feed has not refreshed, so there is no new data.

Light on purpose: one HTTP GET every POLL_INTERVAL_S, gzip, write. No Kafka needed.

    python -m ingest.recorder                 # runs until stopped
    python -m ingest.recorder --max-polls 3   # quick check
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import logging
import os
import signal
import time
from collections.abc import Callable
from pathlib import Path

import httpx
from dotenv import load_dotenv
from google.transit import gtfs_realtime_pb2

from ingest import metrics
from ingest.feed import FeedConfig, FeedError, decode, fetch_raw

log = logging.getLogger("recorder")


def snapshot_path(raw_dir: Path, feed_ts: int) -> Path:
    t = dt.datetime.fromtimestamp(feed_ts, dt.UTC)
    return raw_dir / f"date={t:%Y-%m-%d}" / f"hour={t:%H}" / f"feed_{feed_ts}.pb.gz"


def write_snapshot(raw_dir: Path, feed_ts: int, raw: bytes) -> Path:
    path = snapshot_path(raw_dir, feed_ts)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with gzip.open(tmp, "wb", compresslevel=6) as fh:
        fh.write(raw)
    os.replace(tmp, path)  # atomic: a reader never sees half a file
    return path


def backoff_s(failures: int, base: float = 5.0, cap: float = 300.0) -> float:
    """Exponential backoff after consecutive failures: 5, 10, 20 ... capped at 5 min."""
    if failures <= 0:
        return 0.0
    return min(cap, base * 2 ** (failures - 1))


class Recorder:
    def __init__(
        self,
        cfg: FeedConfig,
        raw_dir: Path,
        interval_s: float,
        on_snapshot: Callable[[gtfs_realtime_pb2.FeedMessage, Path], None] | None = None,
    ):
        self.cfg = cfg
        self.on_snapshot = on_snapshot
        self.raw_dir = raw_dir
        self.interval_s = interval_s
        self.last_feed_ts: int | None = None
        self.failures = 0
        self.stats = {"polls": 0, "written": 0, "unchanged": 0, "errors": 0}
        self.last_error: dict[str, str] | None = None
        self._stop = False

    def stop(self, *_):
        self._stop = True

    def heartbeat(self, status: str, **extra):
        """Overwrite the heartbeat with the current state.

        `last_error` rides along deliberately. The heartbeat is rewritten on every poll, so a
        failure recorded here used to vanish the moment the next poll succeeded -- which is how a
        run could report four errors with no way to find out what any of them were.
        """
        data = {"ts_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), "status": status,
                "last_feed_ts": self.last_feed_ts, **self.stats, **extra}
        if self.last_error is not None and "error" not in data:
            data["last_error"] = self.last_error
        hb = self.raw_dir / "_heartbeat.json"
        hb.parent.mkdir(parents=True, exist_ok=True)
        hb.write_text(json.dumps(data, indent=1))

    def record_error(self, exc: Exception) -> None:
        """Append the failure to `_errors.jsonl`, so it survives the next success.

        Append-only and never rotated on purpose: at four failures in sixteen hundred polls this
        file grows by bytes a day, and a recorder that fails often enough to fill it has a problem
        worth seeing in full.
        """
        entry = {
            "ts_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
            "kind": type(exc).__name__,
            "error": str(exc)[:300],
            "consecutive": self.failures,
            "poll": self.stats["polls"],
        }
        self.last_error = entry
        path = self.raw_dir / "_errors.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")

    def poll_once(self, client: httpx.Client) -> None:
        self.stats["polls"] += 1
        raw = fetch_raw(client, self.cfg)
        msg = decode(raw)
        feed_ts = int(msg.header.timestamp)
        metrics.LAST_POLL.set(time.time())
        metrics.FEED_TS.set(feed_ts)
        metrics.FEED_AGE.set(max(0.0, time.time() - feed_ts))
        metrics.ENTITIES.set(len(msg.entity))
        metrics.SNAPSHOT_BYTES.set(len(raw))
        if feed_ts == self.last_feed_ts:
            self.stats["unchanged"] += 1
            metrics.POLLS.labels("unchanged").inc()
            return
        path = write_snapshot(self.raw_dir, feed_ts, raw)
        self.last_feed_ts = feed_ts
        self.stats["written"] += 1
        metrics.POLLS.labels("ok").inc()
        metrics.SNAPSHOTS.inc()
        log.info("wrote %s entities=%d bytes=%d", path.name, len(msg.entity), len(raw))
        if self.on_snapshot is not None:
            self.on_snapshot(msg, path)

    def run(self, max_polls: int | None = None) -> None:
        with httpx.Client(follow_redirects=True) as client:
            while not self._stop and (max_polls is None or self.stats["polls"] < max_polls):
                started = time.monotonic()
                try:
                    self.poll_once(client)
                    self.failures = 0
                    self.heartbeat("ok")
                except (httpx.HTTPError, FeedError) as exc:
                    self.failures += 1
                    self.stats["errors"] += 1
                    metrics.POLLS.labels("error").inc()
                    log.warning("poll failed (%d in a row): %s", self.failures, exc)
                    self.record_error(exc)
                    self.heartbeat("error", error=str(exc)[:300])
                wait = max(self.interval_s - (time.monotonic() - started), backoff_s(self.failures))
                if max_polls is not None and self.stats["polls"] >= max_polls:
                    break
                end = time.monotonic() + wait
                while not self._stop and time.monotonic() < end:
                    time.sleep(min(1.0, end - time.monotonic()))
        log.info("stopped: %s", self.stats)


def main(argv: list[str] | None = None) -> None:
    load_dotenv()  # before argparse, so .env values become the defaults
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--raw-dir", default=os.environ.get("RAW_DIR", "data/raw"))
    ap.add_argument("--interval", type=float, default=float(os.environ.get("POLL_INTERVAL_S", 30)))
    ap.add_argument("--max-polls", type=int, default=None)
    ap.add_argument("--log-file", default=None)
    ap.add_argument("--metrics-port", type=int, default=None,
                    help="serve Prometheus metrics on this port")
    args = ap.parse_args(argv)

    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if args.log_file:
        Path(args.log_file).parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(args.log_file, encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if args.metrics_port:
        metrics.serve(args.metrics_port)
    rec = Recorder(FeedConfig.from_env(), Path(args.raw_dir), args.interval)
    signal.signal(signal.SIGINT, rec.stop)
    signal.signal(signal.SIGTERM, rec.stop)
    rec.run(max_polls=args.max_polls)


if __name__ == "__main__":
    main()
