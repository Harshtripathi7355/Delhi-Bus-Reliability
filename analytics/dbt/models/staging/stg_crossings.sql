-- One row per (bus, point on route) crossing, in IST, with a time band attached.
--
-- The grain is the static feed's `route_id`, which is already one direction of one working, so
-- it needs no derivation. Earlier versions keyed on a `route_pair` inferred from the id's parity;
-- docs/route_identity.md records why that was wrong and what it cost.
--
-- Source is analytics/crossings.py. Crossings are measured at the static feed's real stops;
-- `stop_id` is null on the handful of routes whose scheduled stop order disagrees with their
-- shape, which fall back to a reference point every 500 m.
with src as (

    select * from read_parquet('{{ var("crossings_path") }}')

)

select
    service_date,
    route_id,
    route_key,
    direction_id,
    ref_point_m,
    stop_id,
    stop_name,
    trip_id,
    vehicle_id,
    crossing_ts,
    to_timestamp(crossing_ts) at time zone 'Asia/Kolkata'            as crossing_ist,
    gap_s,
    confidence,
    ambiguous,
    case
        when hour(to_timestamp(crossing_ts) at time zone 'Asia/Kolkata') between 4 and 6  then 'early'
        when hour(to_timestamp(crossing_ts) at time zone 'Asia/Kolkata') between 7 and 10 then 'am_peak'
        when hour(to_timestamp(crossing_ts) at time zone 'Asia/Kolkata') between 11 and 15 then 'midday'
        when hour(to_timestamp(crossing_ts) at time zone 'Asia/Kolkata') between 16 and 20 then 'pm_peak'
        else 'night'
    end                                                              as time_band
from src
