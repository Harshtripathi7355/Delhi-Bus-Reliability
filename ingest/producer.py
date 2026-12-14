"""Kafka (Redpanda) producer for vehicle position records.

Key = vehicle_id, so all events of one bus land on one partition and stay in order
(needed later for per-vehicle state: implied speed, GPS jumps, arrival inference).
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterable
from typing import Any

from confluent_kafka import Producer

log = logging.getLogger("producer")

TOPIC_RAW = os.environ.get("TOPIC_RAW", "vehicle_positions.raw")


def producer_config(bootstrap: str | None = None) -> dict[str, Any]:
    return {
        "bootstrap.servers": bootstrap or os.environ.get("KAFKA_BOOTSTRAP", "localhost:19092"),
        "client.id": "dilli-bus-pulse-ingest",
        # Durability: wait for all in-sync replicas; idempotence stops broker-side
        # duplicates on producer retries (same partition, in order).
        "acks": "all",
        "enable.idempotence": True,
        # Throughput: one feed snapshot is ~3.6k small messages; batch + compress them.
        "linger.ms": 50,
        "batch.size": 256 * 1024,
        "compression.type": "zstd",
    }


class PositionProducer:
    def __init__(self, bootstrap: str | None = None, topic: str = TOPIC_RAW):
        self.topic = topic
        self._p = Producer(producer_config(bootstrap))
        self.delivered = 0
        self.failed = 0

    def _on_delivery(self, err, _msg):
        if err is None:
            self.delivered += 1
        else:
            self.failed += 1
            log.error("delivery failed: %s", err)

    def send(self, records: Iterable[dict[str, Any]]) -> int:
        n = 0
        for r in records:
            while True:
                try:
                    self._p.produce(
                        self.topic,
                        key=r["vehicle_id"].encode(),
                        value=json.dumps(r, separators=(",", ":")).encode(),
                        timestamp=int(r["feed_ts"]) * 1000,
                        on_delivery=self._on_delivery,
                    )
                    break
                except BufferError:  # local queue full: let it drain, then retry
                    self._p.poll(0.5)
            n += 1
        self._p.poll(0)
        return n

    def flush(self, timeout_s: float = 30.0) -> int:
        """Returns the number of messages still undelivered (0 = all good)."""
        return self._p.flush(timeout_s)
