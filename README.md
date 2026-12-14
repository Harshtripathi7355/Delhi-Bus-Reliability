# Delhi GTFS-RT recordings

Bronze Parquet per UTC hour: `date=YYYY-MM-DD/hour=HH/part-<run_id>.parquet` (one file per recorder run;
read with a glob such as `date=*/hour=*/*.parquet` and dedupe on (vehicle_id, vehicle_ts)).
Rows = one vehicle position per feed snapshot (schema: ingest/to_parquet.py on main).
Recorded by scripts/cloud_record.sh. Hours can be partial if the recorder restarted.
