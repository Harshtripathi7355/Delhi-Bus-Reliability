# The official Spark image ships Python but not pandas or pyarrow, which
# applyInPandasWithState needs. This adds just those.
FROM apache/spark:4.0.1-python3

USER root
RUN pip install --no-cache-dir "pandas>=2.2,<3" "pyarrow>=17,<22"
USER spark
