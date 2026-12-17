-- The official path of each route the buses were actually seen on, with how far they strayed
-- from it. Built by analytics/route_shapes.py; `confidence = 'good'` is the set the crossings
-- were measured against.
select
    route_id,
    route_key,
    direction_id,
    route_short_name,
    shape_id,
    n_shapes,
    n_trips_scheduled,
    n_fixes_observed,
    n_fixes_in_extent,
    length_m,
    median_fit_m,
    p90_fit_m,
    pct_within_150m,
    confidence
from read_parquet('{{ var("route_shapes_path") }}')
