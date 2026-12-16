# 006. Separate environments for dbt and for Spark

**Status:** accepted · 2026-12-17

## Context

Two tools would not sit in the project's environment.

**dbt.** `gtfs-realtime-bindings` requires protobuf 7; `dbt-core` requires protobuf 6 or older.
Resolving them together dragged dbt back to 1.7.9, which then crashed in CI — on Linux only, while
writing its own resource-report log event, calling `MessageToJson` with an argument protobuf 5
removed. It passed locally because that event does not fire on Windows.

**Spark.** PySpark in local mode fails on this machine before it starts: Spark's Windows launcher
scripts break on the spaces in `C:\Program Files\Java\jdk-17` and in the project's own path.

## Decision

- **dbt** lives in `.venv-dbt` with a current `dbt-core` (1.12.8), created by
  `scripts/setup_dbt.ps1` or `scripts/setup_dbt.sh`. `duckdb` is pinned to the same major version on
  both sides so the two read the same warehouse file.
- **Spark** runs as a compose service built on `apache/spark`, with pandas and pyarrow added for
  `applyInPandasWithState`. Inside the stack it reaches `redpanda:9092` by name.

## Consequences

- Both tools run current versions instead of whatever a single resolver could satisfy.
- Two extra setup steps, both scripted and both in CI, and a reader has to know which environment a
  command belongs to. The run commands in the README name them explicitly.
- Spark in a container is also how it would run anywhere else, and removes host Java from the
  picture — but a container start costs a few seconds, and the project path has to be mounted.
- The duckdb pin is now load-bearing in two places. If dbt-duckdb and the analytics code ever want
  different majors, the warehouse file has to become Parquet handoffs instead.
