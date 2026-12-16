# Airflow with the project's own dependencies, so the DAGs can call the pipeline modules
# directly instead of shelling out to a second container.
#
# dbt gets a separate virtualenv inside the image for the same reason it does on the host:
# dbt-core pins protobuf 4.x and gtfs-realtime-bindings needs 7.x. See docs/adr/006.
FROM apache/airflow:3.4.1-python3.12

USER airflow

# Only the batch tier runs under Airflow. confluent-kafka, pyspark and streamlit are left out:
# the streaming job is its own container and the app is run by hand.
RUN pip install --no-cache-dir \
      "duckdb>=1.3,<2" \
      "gtfs-realtime-bindings>=3.0.0" \
      "httpx>=0.29.0" \
      "pandas>=3.1.2" \
      "prometheus-client>=0.27.0" \
      "pyarrow>=26.0.1" \
      "pyproj>=3.8.0" \
      "python-dotenv>=1.2.4" \
      "shapely>=2.2.0" \
      "tabulate>=0.10.0"

RUN python -m venv /home/airflow/dbt-venv \
 && /home/airflow/dbt-venv/bin/pip install --no-cache-dir --upgrade pip \
 && /home/airflow/dbt-venv/bin/pip install --no-cache-dir "dbt-duckdb>=1.9,<2" "duckdb>=1.3,<2"

ENV PYTHONPATH=/opt/project \
    DBT_PROFILES_DIR=/opt/project/analytics/dbt \
    DBT_TARGET_PATH=/tmp/dbt-target
