-- The route report card: one row per route direction, time band and service day.
--
-- The grain is the static feed's `route_id`, so a row is one named working in one direction --
-- 102AUP, not an id guessed to be half of a pair. The bus number and direction are joined on for
-- labelling; `route_key` is the number both directions share.
--
-- Bunching and gaps are measured against the route's **own** typical headway for that time band,
-- because the feed has no schedule to compare with (docs/data_profile.md). So these say "this
-- route's service is uneven compared with how it usually runs", not "the route is off timetable".
with headways as (

    select * from {{ ref('fct_headways') }}

),

typical as (

    -- One expected headway per route, direction and band: the median of everything observed there.
    select
        service_date,
        route_id,
        time_band,
        quantile_cont(headway_s, 0.5) as typical_headway_s
    from headways
    group by 1, 2, 3

),

flagged as (

    select
        h.*,
        t.typical_headway_s,
        h.headway_s < {{ var('bunching_alpha') }} * t.typical_headway_s as is_bunched,
        h.headway_s > {{ var('gap_beta') }}       * t.typical_headway_s as is_gap
    from headways h
    join typical t using (service_date, route_id, time_band)

),

headway_agg as (

    select
        service_date,
        route_id,
        time_band,
        count(*)                                               as headways,
        count(distinct vehicle_id)                             as buses,
        any_value(typical_headway_s)                           as typical_headway_s,
        100.0 * count(*) filter (where is_bunched) / count(*)   as bunching_pct,
        100.0 * count(*) filter (where is_gap)     / count(*)   as gap_pct
    from flagged
    group by 1, 2, 3

),

point_agg as (

    -- Averaged over points, each point counting once: this is what a passenger at a random point
    -- on the route waits. Weighting by headway count would favour the busiest points.
    select
        service_date,
        route_id,
        time_band,
        count(*)       as points_measured,
        avg(awt_min)   as awt_min,
        max(awt_min)   as worst_point_awt_min
    from {{ ref('mart_point_wait') }}
    group by 1, 2, 3

)

select
    h.service_date,
    h.route_id,
    r.route_short_name,
    r.route_key,
    r.direction_id,
    r.direction_name,
    h.time_band,
    h.headways,
    h.buses,
    p.points_measured,
    round(h.typical_headway_s / 60.0, 2) as typical_headway_min,
    round(p.awt_min, 2)                  as awt_min,
    round(p.worst_point_awt_min, 2)      as worst_point_awt_min,
    round(h.bunching_pct, 1)             as bunching_pct,
    round(h.gap_pct, 1)                  as gap_pct,
    -- A score out of 100, high is better. Waiting is weighted twice as heavily as unevenness,
    -- because waiting is what a passenger feels; see the README for the caveats.
    round(greatest(0, 100
        - 2.0 * least(p.awt_min, 30)
        - 0.8 * h.bunching_pct
        - 0.4 * h.gap_pct
    ), 1)                                as reliability_score
from headway_agg h
join point_agg p using (service_date, route_id, time_band)
left join {{ ref('stg_routes') }} r using (route_id)
where h.headways >= {{ var('min_headways_per_route') }}
