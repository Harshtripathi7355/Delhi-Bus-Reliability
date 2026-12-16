"""Shared pieces for the dilli-bus-pulse DAGs.

This lives in orchestration/, not airflow/, because a top-level `airflow` directory on
PYTHONPATH shadows the installed Airflow package and every DAG then fails to import.

The repository is mounted at /opt/project and the DAGs run its modules in place, so a DAG task
does exactly what the README's command does. Nothing here reaches outside that directory.
"""

from __future__ import annotations

import pendulum

PROJECT = "/opt/project"
IST = pendulum.timezone("Asia/Kolkata")

# Every task is a plain command. Failures surface as a non-zero exit, which is what Airflow wants,
# and the same line can be pasted into a terminal when a run needs chasing down.
DEFAULT_ARGS = {
    "retries": 2,
    "retry_delay": pendulum.duration(minutes=5),
    "retry_exponential_backoff": True,
    "max_retry_delay": pendulum.duration(minutes=30),
}

TAGS = ["dilli-bus-pulse"]


def py(module: str, *args: str) -> str:
    """A shell command running one of the project's modules."""
    return " ".join(["cd", PROJECT, "&&", "python", "-m", module, *args])


def dbt(*args: str) -> str:
    """A shell command running dbt from its own virtualenv."""
    return " ".join(
        ["cd", f"{PROJECT}/analytics/dbt", "&&", "/home/airflow/dbt-venv/bin/dbt", *args]
    )
