-- One row per (bus, point on route) crossing, in IST, with a time band attached.
-- Source is analytics/crossings.py; see docs/data_profile.md for why points stand in for stops.
with src as (

    select * from read_parquet('{{ var("crossings_path") }}')

)

select
    service_date,
    route_pair,
    direction,
    ref_point_m,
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
