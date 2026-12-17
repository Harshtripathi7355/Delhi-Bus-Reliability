"""Structure checks for the Airflow DAGs.

Airflow is not a dependency of this project -- it only exists inside its own image -- so these
skip unless it happens to be installed. The DAGs are parsed for real in CI, which builds the
image and runs `airflow dags list`; see .github/workflows/ci.yml.
"""

from pathlib import Path

import pytest

pytest.importorskip(
    "airflow.models.dagbag", reason="Airflow runs in its own container, not in .venv"
)

DAGS = Path(__file__).resolve().parents[1] / "orchestration" / "dags"


@pytest.fixture(scope="module")
def dagbag():
    import sys

    sys.path.insert(0, str(DAGS))  # the DAGs import `common` as a sibling, as Airflow does
    from airflow.models.dagbag import DagBag

    return DagBag(dag_folder=str(DAGS), include_examples=False)


def test_every_dag_file_parses(dagbag):
    assert dagbag.import_errors == {}


def test_the_dags_are_there(dagbag):
    assert set(dagbag.dag_ids) == {
        "dbp_hourly_compaction",
        "dbp_daily_analytics",
        "dbp_static_refresh",
        "dbp_weekly_report",
    }


def test_nothing_backfills(dagbag):
    # These rebuild from whatever is on disk, so a backfill would rerun the same work N times.
    for dag in dagbag.dags.values():
        assert dag.catchup is False, dag.dag_id
        assert dag.max_active_runs == 1, dag.dag_id


def test_the_daily_chain_runs_in_order(dagbag):
    dag = dagbag.dags["dbp_daily_analytics"]
    order = ["silver", "route_geometry", "crossings", "dbt_build"]
    for earlier, later in zip(order, order[1:], strict=False):
        assert later in {t.task_id for t in dag.get_task(earlier).downstream_list}
    # The write-ups only read, so they fan out from the marts instead of queueing up.
    assert {t.task_id for t in dag.get_task("dbt_build").downstream_list} == {
        "profile_rt",
        "profile_trips",
        "validate_interpolation",
    }


def test_every_task_has_a_timeout(dagbag):
    # A hung task on a laptop is worse than a failed one: it holds the only slot there is.
    for dag in dagbag.dags.values():
        for task in dag.tasks:
            if task.task_id == "is_a_url_configured":
                continue  # a boolean check against the environment, nothing to hang on
            assert task.execution_timeout is not None, f"{dag.dag_id}.{task.task_id}"
