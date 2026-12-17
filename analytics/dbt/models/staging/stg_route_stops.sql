-- Each route's real stops, placed along its official path by analytics/route_stops.py.
--
-- `ref_point_m` is in the same metres along the same line that stg_crossings measures crossings
-- at, so a stop and a crossing are directly comparable. Not yet used for arrivals: crossings
-- still fall on reference points every 500 m. The two turn out to be almost the same resolution
-- -- the median gap between real stops is 492 m against the stand-in's flat 500 m.
select
    route_id,
    route_short_name,
    shape_id,
    stop_id,
    stop_name,
    stop_sequence,
    ref_point_m,
    offset_m,
    n_stops,
    monotonic_pct,
    usable
from read_parquet('{{ var("route_stops_path") }}')
