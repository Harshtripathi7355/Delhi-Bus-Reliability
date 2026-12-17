-- One row per reference point on a route direction: how much traffic it carries, and whether the
-- route's own path passes close to itself there.
--
-- fct_headways drops the flagged points: a position on a stretch the route drives twice cannot be
-- placed on one strand of the path, so the gap measured there is between the wrong pair of buses
-- (analytics/crossings.py, docs/validation.md). They are 6.5% of points and carry 68% of the
-- interpolation error tail.
--
-- The app reads this to draw those stretches differently on the route map. Without it the map
-- shows one unbroken line and the reader has no way to tell measured route from unmeasured.
select
    route_id,
    ref_point_m,
    any_value(stop_id)   as stop_id,
    any_value(stop_name) as stop_name,
    bool_or(ambiguous)                                      as ambiguous,
    count(*)                                                as crossings,
    count(*) filter (where confidence in ('high', 'medium')) as usable_crossings,
    count(distinct vehicle_id)                              as buses
from {{ ref('stg_crossings') }}
group by route_id, ref_point_m
