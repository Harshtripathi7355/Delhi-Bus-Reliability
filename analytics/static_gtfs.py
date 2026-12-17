"""Load the static GTFS feed into parquet, and give every route its real identity.

The realtime feed carries a bare numeric `route_id` and nothing else, so until the static feed
arrived this project had to *guess* which two ids were the two directions of one road. The guess
was `route_pair = (route_id + 1) / 2, direction = route_id % 2`. The static feed shows it is wrong
for 470 of 2,103 groups: route ids are not contiguous, so the arithmetic glues unrelated routes
together -- 102LSTLDOWN with 102STLDOWN, 119LSTL-BD-1UP with 120AUP. See docs/route_identity.md.

`routes.txt` carries the answer directly: `route_short_name` is the bus number with UP or DOWN
appended, so the number is the physical route and the suffix is the direction. This module writes
that out as `dim_routes`, along with the stops, trips, shapes and schedule the rest of the feed
has never had.

Nothing here reads the realtime feed. The output is dimensions only; joining them to observed
positions happens in dbt.

    python -m analytics.static_gtfs --gtfs data/static/gtfs --out data/static_parquet
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import duckdb

log = logging.getLogger("static_gtfs")

GTFS_DIR = Path("data/static/gtfs")
OUT_DIR = Path("data/static_parquet")

# The feed is 120 MB of stop_times on a 16 GB laptop with no GPU, so DuckDB is held down
# rather than left to take what it likes.
MEMORY_LIMIT = "3GB"
THREADS = 2

REQUIRED = ("agency.txt", "routes.txt", "trips.txt", "stops.txt", "stop_times.txt")
OPTIONAL = ("shapes.txt", "calendar.txt", "calendar_dates.txt", "feed_info.txt", "frequencies.txt")


def read_csv(path: Path) -> str:
    """A read_csv call that never guesses a type.

    Every GTFS field is text in the file; ids especially are text that happens to look numeric,
    and letting the sniffer make `route_id` a bigint in one table and a varchar in another is how
    joins silently return nothing.
    """
    return f"read_csv('{path.as_posix()}', header=true, all_varchar=true, ignore_errors=false)"


def connect() -> duckdb.DuckDBPyConnection:
    return duckdb.connect(config={"memory_limit": MEMORY_LIMIT, "threads": str(THREADS)})


def direction_of(expr: str) -> str:
    """SQL for the direction encoded in a route_short_name: 1 for UP, 0 for DOWN, NULL if absent."""
    return (
        f"case when upper({expr}) like '%UP' then 1 "
        f"when upper({expr}) like '%DOWN' then 0 end"
    )


def base_of(expr: str) -> str:
    """SQL for the bus number with the UP/DOWN suffix stripped."""
    return f"regexp_replace({expr}, '(UP|DOWN)$', '', 'i')"


def build_routes(con: duckdb.DuckDBPyConnection, gtfs: Path) -> None:
    """dim_routes: the real route identity, replacing the derived route_pair.

    `route_key` is the bus number as printed on the bus. `direction_id` is 1 for the UP working
    and 0 for DOWN. 48 of 2,574 routes carry neither suffix; they keep a null direction rather
    than being forced into one.
    """
    con.execute(f"""
        create or replace table dim_routes as
        select
            route_id,
            agency_id,
            route_short_name,
            route_long_name,
            route_desc,
            {base_of('route_short_name')}      as route_key,
            {direction_of('route_short_name')} as direction_id,
            case when route_type = '3' then 'bus' else route_type end as route_type
        from {read_csv(gtfs / 'routes.txt')}
    """)


def build_stops(con: duckdb.DuckDBPyConnection, gtfs: Path) -> None:
    con.execute(f"""
        create or replace table dim_stops as
        select
            stop_id,
            stop_code,
            stop_name,
            cast(stop_lat as double) as stop_lat,
            cast(stop_lon as double) as stop_lon
        from {read_csv(gtfs / 'stops.txt')}
        where try_cast(stop_lat as double) is not null
          and try_cast(stop_lon as double) is not null
    """)


def build_trips(con: duckdb.DuckDBPyConnection, gtfs: Path) -> None:
    con.execute(f"""
        create or replace table dim_trips as
        select
            trip_id,
            route_id,
            service_id,
            shape_id,
            trip_headsign,
            -- The trip_id encodes whether this is a full-length working or a short turn, which
            -- matters: a short turn that is counted as a full trip looks like a missing bus.
            case
                when upper(trip_id) like '%\\_FULL\\_%' escape '\\'  then 'full'
                when upper(trip_id) like '%\\_SHORT\\_%' escape '\\' then 'short'
            end as working
        from {read_csv(gtfs / 'trips.txt')}
    """)


def build_stop_times(con: duckdb.DuckDBPyConnection, gtfs: Path) -> None:
    """The schedule, with times as seconds after midnight.

    GTFS times run past 24:00:00 for trips that cross midnight, so they are not clock times and
    cannot be cast to one. Seconds after the service day's midnight keeps the arithmetic honest.
    """
    secs = lambda col: (  # noqa: E731
        f"cast(split_part({col}, ':', 1) as int) * 3600 "
        f"+ cast(split_part({col}, ':', 2) as int) * 60 "
        f"+ cast(split_part({col}, ':', 3) as int)"
    )
    con.execute(f"""
        create or replace table fct_stop_times as
        select
            trip_id,
            stop_id,
            cast(stop_sequence as int) as stop_sequence,
            {secs('arrival_time')}     as arrival_s,
            {secs('departure_time')}   as departure_s,
            try_cast(stop_dist as double) as stop_dist
        from {read_csv(gtfs / 'stop_times.txt')}
        where length(arrival_time) >= 7 and length(departure_time) >= 7
    """)


def build_shapes(con: duckdb.DuckDBPyConnection, gtfs: Path) -> None:
    """Each shape as one LINESTRING, which is what the derived geometry was standing in for."""
    con.execute(f"""
        create or replace table dim_shapes as
        with pts as (
            select
                shape_id,
                cast(shape_pt_sequence as int) as seq,
                cast(shape_pt_lon as double)   as lon,
                cast(shape_pt_lat as double)   as lat
            from {read_csv(gtfs / 'shapes.txt')}
            where try_cast(shape_pt_lat as double) is not null
              and try_cast(shape_pt_lon as double) is not null
        )
        select
            shape_id,
            count(*) as n_points,
            'LINESTRING (' || string_agg(lon || ' ' || lat, ', ' order by seq) || ')' as wkt_wgs84
        from pts
        group by 1
        having count(*) >= 2
    """)


def build_calendar(con: duckdb.DuckDBPyConnection, gtfs: Path) -> None:
    con.execute(f"""
        create or replace table dim_calendar as
        select * from {read_csv(gtfs / 'calendar.txt')}
    """)


BUILDERS = {
    "dim_routes": (build_routes, "routes.txt"),
    "dim_stops": (build_stops, "stops.txt"),
    "dim_trips": (build_trips, "trips.txt"),
    "fct_stop_times": (build_stop_times, "stop_times.txt"),
    "dim_shapes": (build_shapes, "shapes.txt"),
    "dim_calendar": (build_calendar, "calendar.txt"),
}


def missing_files(gtfs: Path) -> list[str]:
    return [name for name in REQUIRED if not (gtfs / name).exists()]


def build(gtfs: Path = GTFS_DIR, out: Path = OUT_DIR) -> dict[str, int]:
    """Write every dimension we can build, and return the row count of each."""
    gaps = missing_files(gtfs)
    if gaps:
        raise FileNotFoundError(
            f"{gtfs} is not a GTFS feed: missing {', '.join(gaps)}. "
            "Unpack the zip there first (ingest/fetch_static.py validates it)."
        )
    out.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    with connect() as con:
        for table, (builder, source) in BUILDERS.items():
            if not (gtfs / source).exists():
                log.warning("%s: no %s in the feed, skipping", table, source)
                continue
            builder(con, gtfs)
            target = out / f"{table}.parquet"
            con.execute(
                f"copy {table} to '{target.as_posix()}' (format parquet, compression zstd)"
            )
            counts[table] = con.execute(f"select count(*) from {table}").fetchone()[0]
            log.info("%s: %s rows -> %s", table, f"{counts[table]:,}", target)
    return counts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--gtfs", type=Path, default=GTFS_DIR)
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    counts = build(args.gtfs, args.out)
    for table, n in counts.items():
        print(f"{n:>12,}  {table}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
