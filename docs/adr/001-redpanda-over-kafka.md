# 001. Redpanda instead of Kafka

**Status:** accepted · 2026-12-14

## Context

The pipeline needs a log that keeps per-bus ordering and can be replayed. It has to run on a
16 GB laptop with no GPU, alongside Spark, DuckDB and a recorder, and a reader should be able to
clone the repository and start the whole thing.

Kafka means a JVM broker plus, in older versions, ZooKeeper. On this machine that is a lot of
resident memory for a single-node development broker.

## Decision

Use **Redpanda**, which speaks the Kafka protocol, as a single container capped at one core and
1 GB (`--mode=dev-container --smp=1 --memory=1G`). Clients are unchanged: `confluent-kafka` for
the producer and Spark's `spark-sql-kafka-0-10` for the consumer, both of which would work against
Kafka with only a bootstrap address change.

## Consequences

- Memory held steady at about 240 MB of the 1 GB cap under replay, leaving room for Spark.
- The schema registry and a console come in the same image, so there is nothing else to run.
- `dev-container` mode relaxes fsync, so this configuration is **not** what you would run in
  production. A production move means a real Kafka or a Redpanda cluster with durability settings
  that match, and that change is a configuration change, not a code change.
- Anything Kafka-specific beyond the protocol — broker internals, JMX metrics, specific
  administration tooling — is not exercised here.
