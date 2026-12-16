# GTFS-RT data profile (auto-generated)

## Coverage

| snapshots | position_rows | first_ist | last_ist | hours_spanned | vehicles | routes | trips |
|---|---|---|---|---|---|---|---|
| 1,022 | 2,785,495 | 2026-12-14 15:07:04 | 2026-12-17 00:41:10 | 57.57 | 6,177 | 2,363 | 37,265 |

## Feed refresh interval (s between consecutive snapshots)

| min | p50 | p90 | max | gaps_over_2min |
|---|---|---|---|---|
| 23 | 25.00 | 31.00 | 166,084 | 5 |

## Vehicles per snapshot, by IST hour

| ist_hour | snapshots | min_vehicles | avg_vehicles | max_vehicles |
|---|---|---|---|---|
| 0 | 160 | 214 | 658.00 | 791 |
| 1 | 149 | 558 | 575.00 | 592 |
| 2 | 71 | 556 | 572.00 | 583 |
| 15 | 114 | 3,615 | 3,772.00 | 4,002 |
| 16 | 126 | 4,007 | 4,404.00 | 4,786 |
| 17 | 102 | 3,046 | 5,045.00 | 5,250 |
| 18 | 61 | 5,451 | 5,479.00 | 5,497 |
| 19 | 74 | 5,411 | 5,463.00 | 5,492 |
| 22 | 97 | 1,898 | 2,395.00 | 2,874 |
| 23 | 68 | 434 | 1,230.00 | 1,895 |

## Field presence (% of rows)

| trip_id | route_id | start_time | speed | bearing | vehicle_ts | label |
|---|---|---|---|---|---|---|
| 100.00 | 100.00 | 100.00 | 100.00 | 0.00 | 100.00 | 100.00 |

## Data quality (cleaning-rule inputs)

| rows | pct_zero_or_null | pct_outside_ncr | dup_vehicle_in_same_snapshot | pct_repeated_fix | pct_stale_over_5min | pct_vehicle_ts_in_future |
|---|---|---|---|---|---|---|
| 2,785,495 | 0.00 | 0.04 | 0 | 28.77 | 2.24 | 0.01 |

## Latency: feed_ts − vehicle_ts (s), distinct fixes only

| p50 | p90 | p99 | max |
|---|---|---|---|
| 13.00 | 34.00 | 151.00 | 897 |

## Per-vehicle reporting interval (s between distinct GPS fixes)

| p10 | p50 | p90 | p99 | pct_gaps_over_5min |
|---|---|---|---|---|
| 22.00 | 33.00 | 60.00 | 360.00 | 1.04 |

## Speed (m/s per the GTFS-RT spec)

| pct_zero | p50 | p90 | p99 | max | rows_over_100kmph |
|---|---|---|---|---|---|
| 20.60 | 6.94 | 19.05 | 31.18 | 55.28 | 50,127 |

## Trip descriptors

| schedule_relationship | rows | pct_tripid_is_route_hh_mm_n | pct_tripid_hhmm_eq_start_time |
|---|---|---|---|
| ADDED | 2,785,495 | 100.00 | 80.93 |

## Vehicle registration prefixes (top 10)

| prefix | vehicles |
|---|---|
| DL51EV | 1,144 |
| DL1PD5 | 858 |
| DL1PD8 | 793 |
| DL1PD4 | 725 |
| DL1PD7 | 710 |
| DL1PD9 | 706 |
| DL51GD | 650 |
| DL1PD6 | 411 |
| DL1PE0 | 180 |

## Busiest routes (distinct vehicles seen)

| route_id | vehicles | trips |
|---|---|---|
| 3475 | 86 | 126 |
| 2229 | 85 | 106 |
| 3691 | 82 | 147 |
| 3476 | 81 | 106 |
| 641 | 79 | 151 |
| 2232 | 74 | 83 |
| 3677 | 63 | 74 |
| 642 | 62 | 79 |
| 4119 | 61 | 69 |
| 3147 | 59 | 68 |
