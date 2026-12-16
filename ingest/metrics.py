"""Prometheus metrics for the ingestion side.

Deliberately few, and each one answers a question an operator actually asks at 3 a.m.:

* is the feed still arriving?            -> dbp_last_successful_poll_timestamp_seconds
* is it arriving *fresh*?                -> dbp_feed_age_seconds
* how many buses are reporting?          -> dbp_feed_entities
* is anything being rejected or lost?    -> dbp_polls_total{status}, dbp_records_produced_total

A gauge of "when did this last work" beats a counter of successes: alerting on
`time() - dbp_last_successful_poll_timestamp_seconds > 300` catches a silent feed, a crashed
poller and a hung HTTP call alike, which three separate counters would not.
"""

from __future__ import annotations

import logging

from prometheus_client import Counter, Gauge, start_http_server

log = logging.getLogger("metrics")

POLLS = Counter("dbp_polls_total", "Feed polls attempted", ["status"])
SNAPSHOTS = Counter("dbp_snapshots_written_total", "New feed snapshots archived")
RECORDS = Counter("dbp_records_produced_total", "Vehicle position records produced to Kafka")
LAST_POLL = Gauge(
    "dbp_last_successful_poll_timestamp_seconds", "Unix time of the last successful poll"
)
FEED_TS = Gauge("dbp_feed_timestamp_seconds", "Feed header timestamp of the newest snapshot")
FEED_AGE = Gauge("dbp_feed_age_seconds", "Now minus the newest feed header timestamp")
ENTITIES = Gauge("dbp_feed_entities", "Vehicles in the newest snapshot")
SNAPSHOT_BYTES = Gauge("dbp_snapshot_bytes", "Size of the newest raw snapshot, uncompressed")


def serve(port: int) -> None:
    start_http_server(port)
    log.info("metrics on http://0.0.0.0:%d/metrics", port)
