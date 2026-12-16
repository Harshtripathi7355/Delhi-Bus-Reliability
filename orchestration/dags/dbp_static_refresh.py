"""Pick up the static GTFS schedule, if and when it ever becomes available.

The realtime feed has no schedule in it, so stops, shapes and planned times all have to come from
a static GTFS zip. None is reachable today: the API key does not serve it and the portal needs a
browser (docs/data_profile.md). So this DAG checks whether a URL has been configured and skips the
rest when it has not. A skipped run is the honest outcome -- it says "there was nothing to fetch",
not "the schedule is up to date".

When a zip does arrive, the loader for the `dim_*` tables goes in after `fetch`, and the realtime
metrics that need a schedule -- excess wait time, on-time performance, trips that never ran --
become computable for the first time.
"""

from __future__ import annotations

import sys

import pendulum
from airflow.providers.standard.operators.bash import BashOperator
from airflow.providers.standard.operators.python import ShortCircuitOperator
from airflow.sdk import DAG
from common import DEFAULT_ARGS, IST, PROJECT, TAGS, py

if PROJECT not in sys.path:
    sys.path.insert(0, PROJECT)


def _is_configured() -> bool:
    from ingest.fetch_static import static_url

    url = static_url()
    print(f"static GTFS URL configured: {bool(url)}")
    return bool(url)


with DAG(
    dag_id="dbp_static_refresh",
    description="Fetch and validate the static GTFS schedule (skips while none is published)",
    schedule="0 3 * * *",
    start_date=pendulum.datetime(2026, 12, 14, tz=IST),
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=[*TAGS, "ingest", "static"],
) as dag:
    configured = ShortCircuitOperator(
        task_id="is_a_url_configured",
        python_callable=_is_configured,
    )
    # --require, because reaching this task means a URL was configured: a missing one here is a
    # real failure, not the usual nothing-to-do.
    fetch = BashOperator(
        task_id="fetch",
        bash_command=py("ingest.fetch_static", "--dest", "data/static", "--require"),
        execution_timeout=pendulum.duration(minutes=15),
    )

    configured >> fetch
