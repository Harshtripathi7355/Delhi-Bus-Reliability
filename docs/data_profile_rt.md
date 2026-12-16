# GTFS-RT data profile (auto-generated)

## Coverage

| snapshots | position_rows | first_ist | last_ist | hours_spanned | vehicles | routes | trips |
|---|---|---|---|---|---|---|---|
| 1,633 | 3,134,111 | 2026-12-14 15:07:04 | 2026-12-17 04:45:08 | 61.63 | 6,235 | 2,394 | 39,952 |

## Feed refresh interval (s between consecutive snapshots)

| min | p50 | p90 | max | gaps_over_2min |
|---|---|---|---|---|
| 23 | 24.00 | 30.00 | 166,084 | 5 |

## Vehicles per snapshot, by IST hour

| ist_hour | snapshots | min_vehicles | avg_vehicles | max_vehicles |
|---|---|---|---|---|
| 0 | 207 | 214 | 643.00 | 791 |
| 1 | 299 | 211 | 568.00 | 592 |
| 2 | 221 | 546 | 568.00 | 593 |
| 3 | 151 | 535 | 559.00 | 590 |
| 4 | 113 | 313 | 593.00 | 705 |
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
| 3,134,111 | 0.00 | 0.04 | 0 | 32.13 | 2.69 | 0.01 |

## Latency: feed_ts − vehicle_ts (s), distinct fixes only

| p50 | p90 | p99 | max |
|---|---|---|---|
| 13.00 | 56.00 | 180.00 | 897 |

## Per-vehicle reporting interval (s between distinct GPS fixes)

| p10 | p50 | p90 | p99 | pct_gaps_over_5min |
|---|---|---|---|---|
| 22.00 | 33.00 | 60.00 | 462.00 | 1.08 |

## Speed (m/s per the GTFS-RT spec)

| pct_zero | p50 | p90 | p99 | max | rows_over_100kmph |
|---|---|---|---|---|---|
| 28.00 | 5.69 | 18.52 | 30.61 | 55.28 | 51,248 |

## Trip descriptors

| schedule_relationship | rows | pct_tripid_is_route_hh_mm_n | pct_tripid_hhmm_eq_start_time |
|---|---|---|---|
| ADDED | 3,134,111 | 100.00 | 76.69 |

## Vehicle registration prefixes (top 10)

| prefix | vehicles |
|---|---|
| DL51EV | 1,156 |
| DL1PD5 | 861 |
| DL1PD8 | 800 |
| DL1PD4 | 725 |
| DL1PD7 | 720 |
| DL1PD9 | 718 |
| DL51GD | 653 |
| DL1PD6 | 417 |
| DL1PE0 | 185 |

## Busiest routes (distinct vehicles seen)

| route_id | vehicles | trips |
|---|---|---|
| 3475 | 96 | 140 |
| 3691 | 94 | 175 |
| 2229 | 89 | 115 |
| 641 | 84 | 166 |
| 2232 | 82 | 93 |
| 3476 | 81 | 106 |
| 3677 | 69 | 82 |
| 4119 | 64 | 79 |
| 1530 | 64 | 112 |
| 642 | 62 | 79 |
