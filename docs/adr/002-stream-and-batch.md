# 002. Stream and batch tiers, not pure streaming

**Status:** accepted · 2026-12-14

## Context

The product is a route report card: wait times, bunching and gaps. Those are computed from
**headways**, which are differences between the times successive buses pass the same point. Working
out when a bus passed a point needs the fixes on either side of it, and sometimes the shape of the
whole trip; working out a route's path needs many complete trips.

Meanwhile cleaning, deduplication and "is this GPS fix plausible" have to happen as fixes arrive,
and are useful within seconds.

## Decision

Split by what each tier can actually know.

- **Stream tier** (Spark Structured Streaming, seconds): parse, watermarked deduplication, per-vehicle
  stateful plausibility checks, rejects to a dead-letter topic, writes silver.
- **Batch tier** (DuckDB and dbt, minutes): route geometry, linear referencing, headways, wait time,
  the report card.

The cleaning rules are deliberately duplicated — once in `analytics/silver.py`, once in
`stream/process_positions.py` — with the same thresholds and the same reason strings.

## Consequences

- Each metric is computed where its inputs exist, instead of forcing a windowed streaming
  approximation of something that needs a whole trip.
- Duplicated rules can drift. They are kept adjacent in the two files and share threshold names, but
  nothing yet enforces that they agree. A shared specification, or a test that runs both over the
  same fixtures, is the obvious next step.
- This is Lambda-shaped, with the familiar objection: two code paths for one set of rules. A Kappa
  shape would mean one path, but then the batch-shaped metrics would have to be expressed as
  streaming state, and a route path built from thousands of trips is not a natural streaming
  computation.
