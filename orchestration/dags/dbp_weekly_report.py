"""The weekly report: the same numbers, regenerated every Monday, for diffing week to week.

Runs after the daily chain has rebuilt the marts, not before, so Monday's report covers the week
that has just finished. It reads the marts and writes `docs/weekly_report.md`; it does not rebuild
anything, so a failure here costs a file, not a pipeline.
"""

from __future__ import annotations

import pendulum
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG
from common import DEFAULT_ARGS, IST, TAGS, py

with DAG(
    dag_id="dbp_weekly_report",
    description="Regenerate docs/weekly_report.md from the marts",
    schedule="0 6 * * 1",  # Monday 06:00 IST, after dbp_daily_analytics at 04:30
    start_date=pendulum.datetime(2026, 12, 14, tz=IST),
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=[*TAGS, "analytics"],
) as dag:
    BashOperator(
        task_id="weekly_report",
        # The logical date is the start of the week being reported on; the report wants its end.
        bash_command=py(
            "analytics.weekly_report",
            "--end", "{{ macros.ds_add(ds, -1) }}",
            "--out", "docs/weekly_report.md",
        ),
        execution_timeout=pendulum.duration(minutes=15),
    )
