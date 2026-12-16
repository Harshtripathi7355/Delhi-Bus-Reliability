"""Compact the last hour of raw GTFS-RT snapshots into bronze Parquet.

The recorder writes one gzipped protobuf per feed update, a few thousand small files an hour.
`ingest.to_parquet` turns each finished UTC hour into one sorted Parquet file and skips hours it
has already done, so this DAG is safe to rerun and safe to miss: the next run catches up.

It deliberately does not read the current hour. Running at :20 leaves the previous hour closed.
"""

from __future__ import annotations

import pendulum
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG
from common import DEFAULT_ARGS, TAGS, py

with DAG(
    dag_id="dbp_hourly_compaction",
    description="Raw GTFS-RT snapshots -> bronze Parquet, one file per UTC hour",
    schedule="20 * * * *",
    start_date=pendulum.datetime(2026, 12, 14, tz="UTC"),
    catchup=False,  # to_parquet is incremental on its own; backfilling would just rescan.
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=[*TAGS, "ingest"],
) as dag:
    BashOperator(
        task_id="to_parquet",
        bash_command=py("ingest.to_parquet"),
        # One hour of raw is ~8 MB and takes seconds; anything longer means something is wrong.
        execution_timeout=pendulum.duration(minutes=20),
    )
