import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from analytics.route_geometry import _load_trips, _trip_line, build_route


def test_trip_line_drops_repeated_points():
    line = _trip_line([(77.2, 28.6), (77.2, 28.6), (77.3, 28.6)])
    assert line is not None and len(line.coords) == 2
    assert line.length > 9000  # about 0.1 degrees of longitude in Delhi


def test_trip_line_needs_two_distinct_points():
    assert _trip_line([(77.2, 28.6)]) is None
    assert _trip_line([(77.2, 28.6), (77.2, 28.6)]) is None


def write_silver(tmp_path, rows):
    cols = ["route_id", "trip_id", "vehicle_id", "vehicle_ts", "lat", "lon", "reject_reason"]
    table = pa.Table.from_pylist([dict(zip(cols, r, strict=True)) for r in rows])
    path = tmp_path / "silver.parquet"
    pq.write_table(table, path)
    return path.as_posix()


def straight_route(route_id, n_trips, lat0=28.60, lon0=77.10, jitter=0.0, n_fix=40):
    """n_trips buses running east along one line, each fix 30 s and ~200 m apart."""
    rows = []
    for t in range(n_trips):
        for i in range(n_fix):
            wobble = jitter * ((i + t) % 3 - 1)
            rows.append([str(route_id), f"{route_id}_t{t}", f"BUS{t}",
                         1797000000 + t * 3600 + i * 30, lat0 + wobble, lon0 + i * 0.002, None])
    return rows


def test_route_pair_and_direction_mapping(tmp_path):
    rows = straight_route(2203, 5) + straight_route(2204, 5, lat0=28.61)
    con = duckdb.connect()
    _load_trips(con, write_silver(tmp_path, rows))
    got = con.execute(
        "SELECT DISTINCT route_id, route_pair, direction FROM fixes ORDER BY route_id"
    ).fetchall()
    # Odd id is direction 1, the next even id is direction 0, and both share one pair.
    assert got == [("2203", 1102, 1), ("2204", 1102, 0)]


def test_build_route_scores_a_consistent_route_good(tmp_path):
    con = duckdb.connect()
    _load_trips(con, write_silver(tmp_path, straight_route(2204, 8)))
    geom = build_route(con, 1102, 0)
    assert geom is not None
    assert geom.confidence == "good"
    assert geom.route_ids == "2204" and geom.direction == 0
    assert geom.median_fit_m < 20 and geom.pct_within_150m > 95
    assert 7_000 < geom.length_m < 8_000  # 39 steps of 0.002 degrees of longitude, about 196 m
    assert geom.wkt_wgs84.startswith("LINESTRING")


def test_build_route_flags_an_inconsistent_route_low(tmp_path):
    # Half the trips run along a corridor 3 km to the north: one id, two different paths.
    rows = straight_route(2204, 6) + straight_route(2204, 6, lat0=28.63)
    rows = [[*r[:1], f"{r[1]}_b" if r[4] > 28.62 else r[1], *r[2:]] for r in rows]
    con = duckdb.connect()
    _load_trips(con, write_silver(tmp_path, rows))
    geom = build_route(con, 1102, 0)
    assert geom is not None and geom.confidence == "low"


def test_build_route_needs_enough_trips(tmp_path):
    con = duckdb.connect()
    _load_trips(con, write_silver(tmp_path, straight_route(2204, 2)))
    assert build_route(con, 1102, 0) is None


@pytest.mark.parametrize("n_fix", [5, 20])
def test_build_route_skips_thinly_observed_trips(tmp_path, n_fix):
    con = duckdb.connect()
    _load_trips(con, write_silver(tmp_path, straight_route(2204, 8, n_fix=n_fix)))
    assert build_route(con, 1102, 0) is None  # under MIN_FIXES_PER_TRIP
