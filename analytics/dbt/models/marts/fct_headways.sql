-- Headway = the gap between one bus and the next at the same point on the same route.
-- This is what a passenger waiting at that point actually experiences.
--
-- Two filters, for two different problems:
--   confidence -- only crossings interpolated from a fix gap of at most 5 minutes ('high' or
--     'medium'). A headway measured across a longer hole is an artefact of missing data.
--   ambiguous -- reference points where the route path passes close to itself, so a position
--     cannot be placed on one strand or the other. See analytics/crossings.py.
with crossings as (

    select *
    from {{ ref('stg_crossings') }}
    where confidence in ('high', 'medium')
      and not ambiguous

),

ordered as (

    select
        service_date,
        route_id,
        ref_point_m,
        stop_id,
        stop_name,
        time_band,
        trip_id,
        vehicle_id,
        crossing_ts,
        crossing_ist,
        lag(crossing_ts)  over w as prev_crossing_ts,
        lag(vehicle_id)   over w as prev_vehicle_id
    from crossings
    window w as (
        partition by service_date, route_id, ref_point_m
        order by crossing_ts
    )

)

select
    *,
    crossing_ts - prev_crossing_ts as headway_s
from ordered
where prev_crossing_ts is not null
  -- A bus cannot follow itself: the same vehicle coming round again is a new trip, not a headway.
  and vehicle_id <> prev_vehicle_id
  and crossing_ts - prev_crossing_ts between 10 and 7200
