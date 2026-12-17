"""The daily rebuild: silver, route paths, crossings, dbt marts, then the write-ups.

This is the chain in the README, in order, with the parts that can run side by side doing so.
Each step rewrites its own output, so a failed run is fixed by rerunning it, not by cleaning up.

It runs at 04:30 IST, after the overnight lull, so the day it rebuilds is complete: the project's
service date is IST minus four hours, which puts the boundary at 04:00.
"""

from __future__ import annotations

import pendulum
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG
from common import DEFAULT_ARGS, IST, TAGS, dbt, py

with DAG(
    dag_id="dbp_daily_analytics",
    description="silver -> route paths -> crossings -> dbt marts -> docs",
    schedule="30 4 * * *",
    start_date=pendulum.datetime(2026, 12, 14, tz=IST),
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=[*TAGS, "analytics"],
) as dag:
    silver = BashOperator(
        task_id="silver",
        bash_command=py("analytics.silver"),
        execution_timeout=pendulum.duration(minutes=30),
    )
    # The official paths come from the static feed, so they are rebuilt from it each day rather
    # than derived. If the static feed is absent this task fails and the chain stops, which is
    # correct: crossings measured against a stale path would be wrong without saying so.
    shapes = BashOperator(
        task_id="route_shapes",
        bash_command=py("analytics.route_shapes"),
        execution_timeout=pendulum.duration(minutes=30),
    )
    # Places the static feed's stops on those paths. Crossings are measured at them, so this
    # has to run first; a route whose stop order stops agreeing with its shape drops back to a
    # point every 500 m rather than failing the run.
    stops = BashOperator(
        task_id="route_stops",
        bash_command=py("analytics.route_stops"),
        execution_timeout=pendulum.duration(minutes=20),
    )
    # Still built, though no longer what crossings measure against: it covers the 201 observed
    # routes the static feed does not name, and it is the only check on the official shapes.
    geometry = BashOperator(
        task_id="route_geometry",
        bash_command=py("analytics.route_geometry"),
        execution_timeout=pendulum.duration(hours=1),
    )
    crossings = BashOperator(
        task_id="crossings",
        bash_command=py("analytics.crossings"),
        execution_timeout=pendulum.duration(hours=1),
    )
    # `dbt build` is run, not `dbt run`: the tests are the point. A model that loads but fails its
    # test should fail the DAG, because the app reads these tables.
    marts = BashOperator(
        task_id="dbt_build",
        bash_command=dbt("build"),
        execution_timeout=pendulum.duration(minutes=30),
    )

    # The write-ups only read what the chain produced, so they run side by side at the end.
    profile_rt = BashOperator(
        task_id="profile_rt",
        bash_command=py("analytics.profile_rt", "--out", "docs/data_profile_rt.md"),
        execution_timeout=pendulum.duration(minutes=30),
    )
    profile_trips = BashOperator(
        task_id="profile_trips",
        bash_command=py("analytics.profile_trips", "--out", "docs/data_profile_trips.md"),
        execution_timeout=pendulum.duration(minutes=30),
    )
    # Asks whether yesterday agrees with the days before it. Cheap, and it is the check that
    # decides whether anything else in the report card is worth quoting.
    repeatability = BashOperator(
        task_id="repeatability",
        bash_command=py("analytics.repeatability", "--out", "docs/repeatability.md"),
        execution_timeout=pendulum.duration(minutes=15),
    )
    validation = BashOperator(
        task_id="validate_interpolation",
        bash_command=py(
            "analytics.validate_interpolation", "--max-routes", "980", "--out", "docs/validation.md"
        ),
        execution_timeout=pendulum.duration(minutes=30),
    )

    # route_geometry does not feed crossings any more, so it runs alongside them rather than
    # holding them up, but still before dbt, which reads nothing from it.
    silver >> shapes >> stops >> crossings >> marts
    marts >> [
        profile_rt, profile_trips, validation, repeatability,
    ]
    silver >> geometry
