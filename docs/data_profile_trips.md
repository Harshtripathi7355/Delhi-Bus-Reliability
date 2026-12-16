# Trips and routes in the Delhi GTFS-RT feed (auto-generated)

## Trip lifecycle

| trips | avg_vehicles_per_trip | max_vehicles_per_trip | p50_span_min | p90_span_min | max_span_min | p50_fixes |
|---|---|---|---|---|---|---|
| 51,301 | 1.000 | 1 | 27.600 | 122.200 | 683.000 | 33.000 |

## Is `start_time` a planned time?

`first_seen - start_time`, in seconds. A planned time would sit well before the first sighting; a value near zero means the trip was created as the bus began.

| p5 | p25 | p50 | p75 | p95 | pct_within_1min |
|---|---|---|---|---|---|
| -131.000 | -22.000 | -14.000 | 17.000 | 1,953.000 | 71.100 |

## Vehicles, trips and routes per service day

| service_date | vehicles | avg_trips | max_trips | avg_route_ids | max_route_ids |
|---|---|---|---|---|---|
| 2026-12-14 | 6,146 | 7.800 | 63 | 3.770 | 11 |
| 2026-12-16 | 1,477 | 1.800 | 23 | 1.360 | 5 |
| 2026-12-17 | 977 | 1.300 | 6 | 1.200 | 4 |

## Do `route_id`s come in sibling pairs?

Pairing an odd id with the next even id (`r`, `r+1`).

| route_ids | with_sibling | pct |
|---|---|---|
| 2,444 | 1,896 | 77.600 |

## Are siblings the two directions of one route?

`net_dlat`/`net_dlon` are the average start-to-end displacement of a trip. Opposite signs within a pair mean the two ids run the same corridor in opposite directions; `centre_dist_km` is how far apart the two corridors' midpoints sit.

| route_id | sibling | trips | sibling_trips | net_dlat | sib_net_dlat | net_dlon | sib_net_dlon | centre_dist_km |
|---|---|---|---|---|---|---|---|---|
| 641 | 642 | 124 | 55 | 0.017 | -0.074 | 0.032 | -0.114 | 3.760 |
| 2,203 | 2,204 | 71 | 82 | 0.095 | -0.089 | 0.097 | -0.098 | 1.690 |
| 2,205 | 2,206 | 71 | 72 | 0.007 | -0.006 | 0.100 | -0.101 | 0.910 |
| 3,475 | 3,476 | 74 | 69 | 0.018 | -0.072 | 0.029 | -0.113 | 4.160 |
| 2,097 | 2,098 | 65 | 66 | -0.050 | 0.052 | 0.131 | -0.146 | 1.570 |
| 1,829 | 1,830 | 74 | 56 | 0.077 | -0.091 | -0.041 | 0.043 | 0.850 |
| 3,213 | 3,214 | 48 | 79 | 0.043 | -0.026 | -0.066 | 0.041 | 1.760 |
| 1,529 | 1,530 | 43 | 82 | -0.070 | 0.052 | 0.121 | -0.085 | 1.120 |
| 2,245 | 2,246 | 52 | 69 | 0.057 | -0.045 | 0.082 | -0.065 | 0.130 |
| 1,957 | 1,958 | 58 | 61 | 0.108 | -0.109 | -0.071 | 0.081 | 1.420 |

### How often do siblings disagree?

Share of sibling pairs whose net displacement is opposite on both axes.

| pairs_compared | pct_both_axes_opposed | pct_either_axis_opposed |
|---|---|---|
| 401 | 76.300 | 92.300 |

## Buses in service by hour (IST)

| ist_hour | days | vehicles_seen | route_ids_seen | median_speed_kmph |
|---|---|---|---|---|
| 0 | 2 | 843.000 | 412.000 | 0.000 |
| 1 | 2 | 749.000 | 307.000 | 0.000 |
| 2 | 2 | 652.000 | 264.000 | 0.000 |
| 3 | 1 | 928.000 | 445.000 | 0.000 |
| 4 | 1 | 977.000 | 486.000 | 0.000 |
| 15 | 1 | 4,775.000 | 1,773.000 | 33.500 |
| 16 | 1 | 5,101.000 | 1,722.000 | 35.300 |
| 17 | 1 | 5,500.000 | 1,709.000 | 37.300 |
| 18 | 1 | 5,650.000 | 1,671.000 | 41.300 |
| 19 | 1 | 5,665.000 | 1,706.000 | 42.400 |
| 20 | 1 | 5,523.000 | 1,795.000 | 37.800 |
| 21 | 1 | 4,869.000 | 1,779.000 | 31.700 |
| 22 | 1 | 3,519.000 | 1,591.000 | 25.200 |
| 23 | 1 | 2,096.000 | 1,106.000 | 14.500 |
