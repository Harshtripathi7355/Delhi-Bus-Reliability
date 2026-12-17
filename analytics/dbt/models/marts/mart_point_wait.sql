-- Average Wait Time at each stop on each route, by time band.
--
--     AWT = sum(h^2) / (2 * sum(h))
--
-- For passengers who turn up at a random moment, not to a timetable. It is not the average headway:
-- more people are waiting during a long gap than during a short one, so a bunched service with the
-- same mean headway makes people wait longer. The feed carries no schedule (docs/data_profile.md),
-- so there is no Scheduled Wait Time to subtract and this is AWT, not Excess Wait Time.
select
    service_date,
    route_id,
    ref_point_m,
    any_value(stop_id)   as stop_id,
    any_value(stop_name) as stop_name,
    time_band,
    count(*)                                               as headways,
    count(distinct vehicle_id)                             as buses,
    round(sum(headway_s * headway_s) / (2 * sum(headway_s)) / 60.0, 2) as awt_min,
    round(avg(headway_s) / 60.0, 2)                        as mean_headway_min,
    round(quantile_cont(headway_s, 0.5) / 60.0, 2)         as median_headway_min,
    round(max(headway_s) / 60.0, 2)                        as max_headway_min
from {{ ref('fct_headways') }}
group by service_date, route_id, ref_point_m, time_band
having count(*) >= {{ var('min_headways_per_point') }}
