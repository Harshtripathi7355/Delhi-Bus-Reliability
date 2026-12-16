# 003. Partition by `vehicle_id`

**Status:** accepted · 2026-12-14

## Context

Kafka only guarantees ordering within a partition. Several steps downstream need a bus's own fixes
in order: implied speed and GPS-jump detection compare a fix with that bus's previous one, and
linear referencing needs a trip's fixes in sequence.

The obvious alternatives are `route_id` or `trip_id`.

## Decision

Key messages by **`vehicle_id`** over 6 partitions.

## Consequences

- Every fix of a bus lands on one partition and arrives in order, so the stateful operator keyed by
  `vehicle_id` sees that bus's history without a shuffle.
- Hot partitions are not a real risk here: about 3,600 vehicles report at roughly the same rate, so
  load spreads evenly. `route_id` would have been worse — route sizes vary from 3 buses to 32.
- A trip belongs to exactly one vehicle in this feed (checked: maximum vehicles per trip is 1), so
  keying by vehicle also keeps each trip whole. That is a property of this feed, not of GTFS-RT, and
  it would need rechecking if the feed changed.
- Rebalancing when the vehicle count changes is cheap, since the key space is large relative to the
  partition count.
