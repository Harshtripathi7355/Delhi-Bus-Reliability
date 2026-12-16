"""Spark Structured Streaming: Kafka -> clean, deduped silver + a dead-letter topic.

The stream tier does what has to happen within seconds of a fix arriving:

* **dedupe on event time.** The feed resends a fix until the bus reports a new one, so about 45%
  of messages are repeats. A watermark on the vehicle's own timestamp bounds how long state is
  kept, and `dropDuplicates` drops the repeats inside that window.
* **stateful per-vehicle checks.** Whether a fix is a GPS jump depends on the previous fix of that
  bus, which a stateless row-by-row job cannot know. State is keyed by `vehicle_id` -- the same key
  the producer partitions by, so all of a bus's events land on one partition and arrive in order.
* **reject, never drop.** A bad fix goes to `vehicle_positions.dlq` with its reason. Rejects that
  vanish silently are how a pipeline lies about its own data quality.
* **live state.** The newest fix of every bus is upserted into Postgres for the map, alongside
  per-minute route counts. See `stream/live_state.py` for why the upsert cannot go backwards.

Run it inside the compose stack, where `redpanda:9092` resolves:

    docker compose --profile spark run --rm spark
    docker compose --profile spark run --rm spark /work/stream/process_positions.py --once

Windows note: a local PySpark run fails because Spark's launcher scripts break on the spaces in
"Program Files" and in this project's path, which is why the job runs in a container.
"""

from __future__ import annotations

import argparse
import os
from collections.abc import Iterator

import pandas as pd
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.streaming.state import GroupState, GroupStateTimeout
from pyspark.sql.types import (
    DoubleType,
    FloatType,
    IntegerType,
    LongType,
    StringType,
    StructField,
    StructType,
)

from stream.live_state import make_sink

# The columns live_state needs; selected before collecting so the driver never pulls the rest.
LIVE_COLUMNS = [
    "vehicle_id", "label", "trip_id", "route_id", "lat", "lon", "bearing",
    "vehicle_ts", "feed_ts", "step_m", "step_s",
]

# Must match ingest/messages.py.
MESSAGE_SCHEMA = StructType([
    StructField("schema_version", IntegerType()),
    StructField("feed_ts", LongType()),
    StructField("ingest_ts_ms", LongType()),
    StructField("entity_id", StringType()),
    StructField("vehicle_id", StringType()),
    StructField("label", StringType()),
    StructField("trip_id", StringType()),
    StructField("route_id", StringType()),
    StructField("start_date", StringType()),
    StructField("start_time", StringType()),
    StructField("schedule_relationship", StringType()),
    StructField("lat", DoubleType()),
    StructField("lon", DoubleType()),
    StructField("speed_mps", FloatType()),
    StructField("bearing", FloatType()),
    StructField("vehicle_ts", LongType()),
    StructField("raw_ref", StringType()),
])

# Same thresholds as analytics/silver.py, so the stream and batch tiers agree.
NCR = {"lat_min": 28.0, "lat_max": 29.5, "lon_min": 76.5, "lon_max": 78.0}
STALE_S = 300
JUMP_KMPH = 120.0
WATERMARK = "10 minutes"
STATE_TIMEOUT_MS = 60 * 60 * 1000  # forget a bus unseen for an hour

STEPPED_SCHEMA = StructType([
    *MESSAGE_SCHEMA.fields,
    StructField("step_s", LongType()),
    StructField("step_m", DoubleType()),
    StructField("implied_kmph", DoubleType()),
])

STATE_SCHEMA = StructType([
    StructField("last_ts", LongType()),
    StructField("last_lat", DoubleType()),
    StructField("last_lon", DoubleType()),
])


def haversine_m(lat1, lon1, lat2, lon2):
    """Great-circle metres between two points, vectorised over pandas Series."""
    import numpy as np

    r = 6_371_000.0
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp, dl = np.radians(lat2 - lat1), np.radians(lon2 - lon1)
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * r * np.arcsin(np.sqrt(a))


def add_steps(
    key: tuple, pdfs: Iterator[pd.DataFrame], state: GroupState
) -> Iterator[pd.DataFrame]:
    """Per-vehicle step distance and implied speed, carrying the last fix across batches."""
    if state.hasTimedOut:
        state.remove()
        return

    frames = [df for df in pdfs if not df.empty]
    if not frames:
        return
    pdf = pd.concat(frames).sort_values("vehicle_ts").reset_index(drop=True)

    if state.exists:
        last_ts, last_lat, last_lon = state.get
    else:
        last_ts = last_lat = last_lon = None

    prev_ts = pd.Series([last_ts, *pdf["vehicle_ts"].tolist()[:-1]], dtype="object")
    prev_lat = pd.Series([last_lat, *pdf["lat"].tolist()[:-1]], dtype="object")
    prev_lon = pd.Series([last_lon, *pdf["lon"].tolist()[:-1]], dtype="object")

    step_s = pd.to_numeric(pdf["vehicle_ts"]) - pd.to_numeric(prev_ts, errors="coerce")
    step_m = haversine_m(
        pd.to_numeric(prev_lat, errors="coerce"),
        pd.to_numeric(prev_lon, errors="coerce"),
        pdf["lat"],
        pdf["lon"],
    )
    pdf["step_s"] = step_s.astype("Int64")
    pdf["step_m"] = step_m
    pdf["implied_kmph"] = (step_m / step_s * 3.6).where(step_s > 0)

    newest = pdf.iloc[-1]
    state.update((int(newest["vehicle_ts"]), float(newest["lat"]), float(newest["lon"])))
    state.setTimeoutTimestamp(int(newest["vehicle_ts"]) * 1000 + STATE_TIMEOUT_MS)
    # event_time came in only to carry the watermark; the output schema does not have it.
    yield pdf[[f.name for f in STEPPED_SCHEMA.fields]]


def with_reject_reason(df: DataFrame) -> DataFrame:
    """First matching rule wins, so the reason names the most basic problem."""
    return df.withColumn(
        "reject_reason",
        F.when(
            F.col("lat").isNull() | F.col("lon").isNull()
            | ((F.col("lat") == 0) & (F.col("lon") == 0)),
            F.lit("null_or_zero_coord"),
        )
        .when(
            ~F.col("lat").between(NCR["lat_min"], NCR["lat_max"])
            | ~F.col("lon").between(NCR["lon_min"], NCR["lon_max"]),
            F.lit("outside_ncr"),
        )
        .when(F.col("vehicle_ts").isNull(), F.lit("no_vehicle_ts"))
        .when(F.col("vehicle_ts") > F.col("feed_ts"), F.lit("vehicle_ts_in_future"))
        .when(F.col("feed_ts") - F.col("vehicle_ts") > STALE_S, F.lit("stale"))
        .when(F.col("trip_id").isNull() | F.col("route_id").isNull(), F.lit("no_trip"))
        .when(F.col("implied_kmph") > JUMP_KMPH, F.lit("gps_jump"))
        .otherwise(F.lit(None).cast("string")),
    )


def build_stream(spark: SparkSession, bootstrap: str, topic: str, starting: str) -> DataFrame:
    raw = (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", bootstrap)
        .option("subscribe", topic)
        .option("startingOffsets", starting)
        .option("maxOffsetsPerTrigger", 200_000)
        .load()
    )
    parsed = (
        raw.select(F.from_json(F.col("value").cast("string"), MESSAGE_SCHEMA).alias("m"))
        .select("m.*")
        .withColumn("event_time", F.to_timestamp(F.col("vehicle_ts")))
    )
    # The watermark is set once and propagates: dropping the event-time column would take it
    # with it, and applyInPandasWithState then refuses to use an event-time timeout.
    deduped = parsed.withWatermark("event_time", WATERMARK).dropDuplicates(
        ["vehicle_id", "vehicle_ts"]
    )
    stepped = (
        deduped.groupBy("vehicle_id")
        .applyInPandasWithState(
            add_steps,
            outputStructType=STEPPED_SCHEMA,
            stateStructType=STATE_SCHEMA,
            outputMode="append",
            timeoutConf=GroupStateTimeout.EventTimeTimeout,
        )
    )
    return with_reject_reason(stepped).withColumn(
        # A fix before 04:00 IST belongs to the previous service day.
        "service_date",
        F.to_date(F.from_utc_timestamp(F.to_timestamp(F.col("vehicle_ts")), "Asia/Kolkata")
                  - F.expr("INTERVAL 4 HOURS")),
    )


def make_batch_writer(silver_path: str, bootstrap: str, dlq_topic: str, live_sink=None):
    def write_batch(batch: DataFrame, batch_id: int) -> None:
        batch.persist()
        try:
            valid = batch.filter(F.col("reject_reason").isNull())
            if not valid.isEmpty():
                (valid.write.mode("append").partitionBy("service_date").parquet(silver_path))
                if live_sink is not None:
                    # Collected to the driver on purpose: one micro-batch is at most a few tens of
                    # thousands of rows at Delhi's size, and the upsert is a few thousand rows of
                    # that. A failure here fails the batch, which is what should happen -- a map
                    # quietly serving yesterday's positions is worse than a map that is down.
                    live_sink(valid.select(*LIVE_COLUMNS).toPandas())
            rejects = batch.filter(F.col("reject_reason").isNotNull())
            if not rejects.isEmpty():
                (
                    rejects.select(
                        F.col("vehicle_id").alias("key"),
                        F.to_json(F.struct("*")).alias("value"),
                    )
                    .write.format("kafka")
                    .option("kafka.bootstrap.servers", bootstrap)
                    .option("topic", dlq_topic)
                    .save()
                )
            print(f"batch {batch_id}: {valid.count()} valid, {rejects.count()} rejected",
                  flush=True)
        finally:
            batch.unpersist()

    return write_batch


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--bootstrap", default=os.environ.get("KAFKA_BOOTSTRAP", "redpanda:9092"))
    ap.add_argument("--topic", default="vehicle_positions.raw")
    ap.add_argument("--dlq-topic", default="vehicle_positions.dlq")
    ap.add_argument("--silver", default="/work/data/silver_stream")
    ap.add_argument("--checkpoint", default="/work/data/checkpoints/positions")
    ap.add_argument("--starting", default="earliest", choices=["earliest", "latest"])
    ap.add_argument("--once", action="store_true", help="drain what is there, then stop")
    ap.add_argument("--no-live-state", action="store_true",
                    help="skip the Postgres live-state upsert")
    ap.add_argument("--live-dsn", default=None, help="overrides LIVE_STATE_DSN")
    args = ap.parse_args(argv)

    spark = (
        SparkSession.builder.appName("dilli-bus-pulse-positions")
        .config("spark.sql.shuffle.partitions", "6")
        .config("spark.sql.session.timeZone", "UTC")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")

    stream = build_stream(spark, args.bootstrap, args.topic, args.starting)
    writer = (
        stream.writeStream.outputMode("append")
        .foreachBatch(
            make_batch_writer(
                args.silver,
                args.bootstrap,
                args.dlq_topic,
                None if args.no_live_state else make_sink(args.live_dsn),
            )
        )
        .option("checkpointLocation", args.checkpoint)
        .queryName("positions")
    )
    query = (writer.trigger(availableNow=True) if args.once else writer).start()
    query.awaitTermination()
    print("last progress:", query.lastProgress, flush=True)


if __name__ == "__main__":
    main()
