"""Turn a GTFS-RT FeedMessage into flat bronze records, one per vehicle.

Kept deliberately dumb: no cleaning here. Bad coordinates, duplicates and stale points
are judged downstream (stream tier) so that the raw truth is always in Kafka.
"""

from __future__ import annotations

import time
from typing import Any

from google.transit import gtfs_realtime_pb2

SCHEMA_VERSION = 1

_SCHED_REL = {v: k for k, v in gtfs_realtime_pb2.TripDescriptor.ScheduleRelationship.items()}


def vehicle_records(
    msg: gtfs_realtime_pb2.FeedMessage, raw_ref: str | None = None, ingest_ts: float | None = None
) -> list[dict[str, Any]]:
    feed_ts = int(msg.header.timestamp)
    ingest_ms = int((ingest_ts if ingest_ts is not None else time.time()) * 1000)
    out: list[dict[str, Any]] = []
    for e in msg.entity:
        if not e.HasField("vehicle"):
            continue
        v = e.vehicle
        trip = v.trip if v.HasField("trip") else None
        pos = v.position if v.HasField("position") else None
        out.append(
            {
                "schema_version": SCHEMA_VERSION,
                "feed_ts": feed_ts,
                "ingest_ts_ms": ingest_ms,
                "entity_id": e.id,
                "vehicle_id": v.vehicle.id or e.id,
                "label": v.vehicle.label or None,
                "trip_id": (trip.trip_id or None) if trip else None,
                "route_id": (trip.route_id or None) if trip else None,
                "start_date": (trip.start_date or None) if trip else None,
                "start_time": (trip.start_time or None) if trip else None,
                "schedule_relationship": (
                    _SCHED_REL.get(trip.schedule_relationship) if trip else None
                ),
                "lat": pos.latitude if pos else None,
                "lon": pos.longitude if pos else None,
                "speed_mps": pos.speed if pos and pos.HasField("speed") else None,
                "bearing": pos.bearing if pos and pos.HasField("bearing") else None,
                "vehicle_ts": int(v.timestamp) if v.timestamp else None,
                "raw_ref": raw_ref,
            }
        )
    return out
