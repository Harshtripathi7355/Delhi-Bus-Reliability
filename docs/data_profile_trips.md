# Trips and routes in the Delhi GTFS-RT feed (auto-generated)

## Trip lifecycle

| trips | avg_vehicles_per_trip | max_vehicles_per_trip | p50_span_min | p90_span_min | max_span_min | p50_fixes |
|---|---|---|---|---|---|---|
| 111,741 | 1.000 | 2 | 20.000 | 105.700 | 4,339.000 | 24.000 |

## Is `start_time` a planned time?

`first_seen - start_time`, in seconds. A planned time would sit well before the first sighting; a value near zero means the trip was created as the bus began.

| p5 | p25 | p50 | p75 | p95 | pct_within_1min |
|---|---|---|---|---|---|
| -103.000 | -20.000 | -12.000 | 88.000 | 4,750.000 | 60.400 |

## Vehicles, trips and routes per service day

| service_date | vehicles | avg_trips | max_trips | avg_route_ids | max_route_ids |
|---|---|---|---|---|---|
| 2026-12-14 | 6,146 | 7.800 | 63 | 3.770 | 11 |
| 2026-12-16 | 1,477 | 1.800 | 23 | 1.360 | 5 |
| 2026-12-17 | 6,490 | 8.500 | 39 | 4.750 | 11 |
| 2026-12-18 | 6,125 | 1.000 | 4 | 1.040 | 3 |

## Do `route_id`s come in sibling pairs?

Pairing an odd id with the next even id (`r`, `r+1`).

| route_ids | with_sibling | pct |
|---|---|---|
| 2,600 | 2,074 | 79.800 |

## Are siblings the two directions of one route?

**Superseded, and kept because it is instructive.** The static feed names every route and its direction, so this no longer has to be inferred -- and it showed the inference below was right about the phenomenon and wrong about which ids pair. See [route_identity.md](route_identity.md).

`net_dlat`/`net_dlon` are the average start-to-end displacement of a trip. Opposite signs within a pair mean the two ids run the same corridor in opposite directions; `centre_dist_km` is how far apart the two corridors' midpoints sit.

| route_id | sibling | trips | sibling_trips | net_dlat | sib_net_dlat | net_dlon | sib_net_dlon | centre_dist_km |
|---|---|---|---|---|---|---|---|---|
| 3,475 | 3,476 | 185 | 129 | 0.043 | -0.074 | 0.069 | -0.114 | 1.670 |
| 2,203 | 2,204 | 144 | 160 | 0.091 | -0.083 | 0.092 | -0.093 | 1.720 |
| 641 | 642 | 202 | 91 | 0.026 | -0.075 | 0.048 | -0.118 | 2.790 |
| 2,097 | 2,098 | 139 | 131 | -0.050 | 0.047 | 0.115 | -0.132 | 1.340 |
| 2,205 | 2,206 | 131 | 135 | 0.007 | -0.006 | 0.100 | -0.103 | 1.360 |
| 1,829 | 1,830 | 139 | 119 | 0.077 | -0.078 | -0.039 | 0.039 | 1.080 |
| 1,615 | 1,616 | 124 | 131 | -0.074 | 0.061 | -0.017 | 0.015 | 1.280 |
| 2,065 | 2,066 | 112 | 133 | 0.088 | -0.073 | 0.139 | -0.113 | 1.780 |
| 1,597 | 1,598 | 112 | 133 | -0.130 | 0.116 | 0.057 | -0.056 | 4.200 |
| 2,543 | 2,544 | 124 | 118 | 0.052 | -0.057 | 0.110 | -0.118 | 1.340 |

### How often do siblings disagree?

Share of sibling pairs whose net displacement is opposite on both axes.

| pairs_compared | pct_both_axes_opposed | pct_either_axis_opposed |
|---|---|---|
| 599 | 70.300 | 90.000 |

## Buses in service by hour (IST)

| ist_hour | days | vehicles_seen | route_ids_seen | median_speed_kmph |
|---|---|---|---|---|
| 0 | 3 | 791.000 | 352.000 | 0.000 |
| 1 | 3 | 574.000 | 214.000 | 0.000 |
| 2 | 2 | 652.000 | 264.000 | 0.000 |
| 3 | 1 | 928.000 | 445.000 | 0.000 |
| 4 | 1 | 1,316.000 | 606.000 | 0.000 |
| 5 | 1 | 2,287.000 | 1,069.000 | 19.300 |
| 6 | 1 | 3,597.000 | 1,520.000 | 25.000 |
| 7 | 1 | 5,076.000 | 1,804.000 | 29.000 |
| 8 | 1 | 5,409.000 | 1,700.000 | 31.500 |
| 10 | 1 | 45.000 | 43.000 | 11.400 |
| 11 | 2 | 3,251.000 | 780.000 | 32.900 |
| 15 | 1 | 4,775.000 | 1,773.000 | 33.500 |
| 16 | 1 | 5,101.000 | 1,722.000 | 35.300 |
| 17 | 1 | 5,500.000 | 1,709.000 | 37.300 |
| 18 | 2 | 3,177.000 | 896.000 | 42.000 |
| 19 | 2 | 3,180.000 | 921.000 | 43.000 |
| 20 | 2 | 3,165.000 | 945.000 | 38.200 |
| 21 | 2 | 2,922.000 | 941.000 | 31.000 |
| 22 | 2 | 2,475.000 | 897.000 | 25.400 |
| 23 | 2 | 1,695.000 | 716.000 | 16.500 |
