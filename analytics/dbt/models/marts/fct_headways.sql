-- Headway = the gap between one bus and the next at the same point on the same route.
-- This is what a passenger waiting at that point actually experiences.
--
-- Only crossings interpolated from a fix gap of at most 5 minutes are used ('high' or 'medium'):
-- a headway measured across a longer hole would be an artefact of missing data, not of service.
with crossings as (

    select *
    from {{ ref('stg_crossings') }}
    where confidence in ('high', 'medium')

),

ordered as (

    select
        service_date,
        route_pair,
        direction,
        ref_point_m,
        time_band,
        trip_id,
        vehicle_id,
        crossing_ts,
        crossing_ist,
        lag(crossing_ts)  over w as prev_crossing_ts,
        lag(vehicle_id)   over w as prev_vehicle_id
    from crossings
    window w as (
        partition by service_date, route_pair, direction, ref_point_m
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
