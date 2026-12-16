# Trips and routes in the Delhi GTFS-RT feed (auto-generated)

## Trip lifecycle

| trips | avg_vehicles_per_trip | max_vehicles_per_trip | p50_span_min | p90_span_min | max_span_min | p50_fixes |
|---|---|---|---|---|---|---|
| 48,654 | 1.000 | 1 | 28.000 | 119.800 | 683.000 | 35.000 |

## Is `start_time` a planned time?

`first_seen - start_time`, in seconds. A planned time would sit well before the first sighting; a value near zero means the trip was created as the bus began.

| p5 | p25 | p50 | p75 | p95 | pct_within_1min |
|---|---|---|---|---|---|
| -120.000 | -21.000 | -13.000 | 19.000 | 1,817.000 | 72.600 |

## Vehicles, trips and routes per service day

| service_date | vehicles | avg_trips | max_trips | avg_route_ids | max_route_ids |
|---|---|---|---|---|---|
| 2026-12-14 | 6,146 | 7.800 | 63 | 3.770 | 11 |
| 2026-12-16 | 651 | 1.000 | 3 | 1.040 | 2 |

## Do `route_id`s come in sibling pairs?

Pairing an odd id with the next even id (`r`, `r+1`).

| route_ids | with_sibling | pct |
|---|---|---|
| 2,418 | 1,868 | 77.300 |

## Are siblings the two directions of one route?

`net_dlat`/`net_dlon` are the average start-to-end displacement of a trip. Opposite signs within a pair mean the two ids run the same corridor in opposite directions; `centre_dist_km` is how far apart the two corridors' midpoints sit.

| route_id | sibling | trips | sibling_trips | net_dlat | sib_net_dlat | net_dlon | sib_net_dlon | centre_dist_km |
|---|---|---|---|---|---|---|---|---|
| 2,203 | 2,204 | 71 | 82 | 0.095 | -0.089 | 0.097 | -0.098 | 1.690 |
| 641 | 642 | 83 | 53 | 0.025 | -0.074 | 0.049 | -0.115 | 2.160 |
| 2,205 | 2,206 | 67 | 65 | 0.007 | -0.007 | 0.106 | -0.103 | 1.100 |
| 2,097 | 2,098 | 65 | 66 | -0.050 | 0.052 | 0.131 | -0.146 | 1.570 |
| 1,829 | 1,830 | 73 | 55 | 0.078 | -0.093 | -0.041 | 0.044 | 0.890 |
| 3,475 | 3,476 | 50 | 69 | 0.026 | -0.072 | 0.043 | -0.113 | 2.320 |
| 1,957 | 1,958 | 58 | 61 | 0.108 | -0.109 | -0.071 | 0.081 | 1.420 |
| 2,245 | 2,246 | 52 | 67 | 0.057 | -0.046 | 0.082 | -0.067 | 0.170 |
| 1,597 | 1,598 | 52 | 66 | -0.146 | 0.118 | 0.063 | -0.057 | 3.850 |
| 3,213 | 3,214 | 48 | 66 | 0.043 | -0.031 | -0.066 | 0.049 | 1.170 |

### How often do siblings disagree?

Share of sibling pairs whose net displacement is opposite on both axes.

| pairs_compared | pct_both_axes_opposed | pct_either_axis_opposed |
|---|---|---|
| 392 | 76.000 | 92.100 |

## Buses in service by hour (IST)

| ist_hour | days | vehicles_seen | route_ids_seen | median_speed_kmph |
|---|---|---|---|---|
| 0 | 2 | 800.000 | 394.000 | 0.000 |
| 1 | 1 | 950.000 | 462.000 | 0.000 |
| 2 | 1 | 724.000 | 342.000 | 0.000 |
| 15 | 1 | 4,775.000 | 1,773.000 | 33.500 |
| 16 | 1 | 5,101.000 | 1,722.000 | 35.300 |
| 17 | 1 | 5,500.000 | 1,709.000 | 37.300 |
| 18 | 1 | 5,650.000 | 1,671.000 | 41.300 |
| 19 | 1 | 5,665.000 | 1,706.000 | 42.400 |
| 20 | 1 | 5,523.000 | 1,795.000 | 37.800 |
| 21 | 1 | 4,869.000 | 1,779.000 | 31.700 |
| 22 | 1 | 3,519.000 | 1,591.000 | 25.200 |
| 23 | 1 | 2,096.000 | 1,106.000 | 14.500 |
