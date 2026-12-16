# The official Spark image ships Python but not pandas or pyarrow, which
# applyInPandasWithState needs, nor psycopg, which the live-state sink writes through.
FROM apache/spark:4.0.1-python3

USER root
RUN pip install --no-cache-dir "pandas>=2.2,<3" "pyarrow>=17,<22" "psycopg[binary]>=3.2,<4"
USER spark
