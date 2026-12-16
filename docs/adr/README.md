# Architecture decision records

One file per decision that would be expensive to reverse or that a reader would otherwise
question. Each says what the situation was, what was chosen, and what that costs.

| | Decision |
|---|---|
| [001](001-redpanda-over-kafka.md) | Redpanda instead of Kafka |
| [002](002-stream-and-batch.md) | Stream and batch tiers, not pure streaming |
| [003](003-partition-by-vehicle.md) | Partition by `vehicle_id` |
| [004](004-awt-not-ewt.md) | Average Wait Time, not Excess Wait Time |
| [005](005-derive-route-geometry.md) | Derive route paths from GPS, and use reference points instead of stops |
| [006](006-separate-environments.md) | Separate environments for dbt and for Spark |
