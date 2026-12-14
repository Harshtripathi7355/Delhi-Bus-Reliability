import gzip

from google.transit import gtfs_realtime_pb2

from ingest.messages import vehicle_records
from ingest.replay import schedule
from ingest.snapshots import list_snapshots, read_snapshot, snapshot_ts
from tests.test_recorder import make_feed


def test_vehicle_records_fields():
    msg = gtfs_realtime_pb2.FeedMessage()
    msg.header.gtfs_realtime_version = "2.0"
    msg.header.timestamp = 1797241024
    e = msg.entity.add()
    e.id = "DL51EV4377"
    v = e.vehicle
    v.trip.trip_id = "2742_14_31_2743"
    v.trip.route_id = "2742"
    v.trip.start_date = "20261214"
    v.trip.start_time = "14:31:24"
    v.trip.schedule_relationship = gtfs_realtime_pb2.TripDescriptor.ADDED
    v.position.latitude = 28.62
    v.position.longitude = 77.28
    v.position.speed = 8.4
    v.timestamp = 1797241020
    v.vehicle.id = "DL51EV4377"
    msg.entity.add(id="alert-only")  # no vehicle: must be skipped

    [r] = vehicle_records(msg, raw_ref="x.pb.gz", ingest_ts=1797241025.5)
    assert r["vehicle_id"] == "DL51EV4377"
    assert r["trip_id"] == "2742_14_31_2743" and r["route_id"] == "2742"
    assert r["schedule_relationship"] == "ADDED"
    assert abs(r["speed_mps"] - 8.4) < 1e-4
    assert r["bearing"] is None and r["label"] is None
    assert r["feed_ts"] == 1797241024 and r["vehicle_ts"] == 1797241020
    assert r["ingest_ts_ms"] == 1797241025500


def test_vehicle_records_missing_trip_and_position():
    msg = gtfs_realtime_pb2.FeedMessage()
    msg.header.timestamp = 1
    msg.entity.add(id="X").vehicle.vehicle.id = ""
    [r] = vehicle_records(msg)
    assert r["vehicle_id"] == "X"  # falls back to entity id
    assert r["trip_id"] is None and r["lat"] is None and r["vehicle_ts"] is None


def test_list_and_schedule(tmp_path):
    for ts, hour in [(300, "10"), (100, "09"), (130, "09")]:
        p = tmp_path / "date=2026-12-14" / f"hour={hour}" / f"feed_{ts}.pb.gz"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(gzip.compress(make_feed(ts)))
    files = list_snapshots(tmp_path)
    assert [snapshot_ts(f) for f in files] == [100, 130, 300]
    assert [snapshot_ts(f) for f in list_snapshots(tmp_path, hours="09")] == [100, 130]
    assert [w for w, _ in schedule(files, speed=10)] == [0.0, 3.0, 17.0]
    assert [w for w, _ in schedule(files, speed=0)] == [0.0, 0.0, 0.0]
    assert len(vehicle_records_from(files[0])) == 2


def vehicle_records_from(path):
    from ingest.feed import decode

    return vehicle_records(decode(read_snapshot(path)))
