# GTFS-RT data profile (auto-generated)

## Coverage

| snapshots | position_rows | first_ist | last_ist | hours_spanned | vehicles | routes | trips |
|---|---|---|---|---|---|---|---|
| 2,877 | 6,885,947 | 2026-12-14 15:07:04 | 2026-12-18 11:33:06 | 92.43 | 6,648 | 2,596 | 101,350 |

## Feed refresh interval (s between consecutive snapshots)

| min | p50 | p90 | max | gaps_over_2min |
|---|---|---|---|---|
| 23 | 25.00 | 31.00 | 166,084 | 11 |

## Vehicles per snapshot, by IST hour

| ist_hour | snapshots | min_vehicles | avg_vehicles | max_vehicles |
|---|---|---|---|---|
| 0 | 356 | 148 | 672.00 | 877 |
| 1 | 304 | 211 | 570.00 | 635 |
| 2 | 221 | 546 | 568.00 | 593 |
| 3 | 151 | 535 | 559.00 | 590 |
| 4 | 149 | 313 | 643.00 | 908 |
| 5 | 144 | 491 | 1,135.00 | 1,840 |
| 6 | 135 | 1,840 | 2,674.00 | 3,449 |
| 7 | 125 | 1,967 | 4,235.00 | 4,963 |
| 8 | 45 | 4,980 | 5,170.00 | 5,344 |
| 11 | 9 | 6,091 | 6,126.00 | 6,137 |
| 15 | 114 | 3,615 | 3,772.00 | 4,002 |
| 16 | 126 | 4,007 | 4,404.00 | 4,786 |
| 17 | 102 | 3,046 | 5,045.00 | 5,250 |
| 18 | 142 | 2,740 | 5,568.00 | 5,697 |
| 19 | 192 | 5,411 | 5,592.00 | 5,706 |
| 20 | 50 | 5,173 | 5,465.00 | 5,587 |
| 21 | 68 | 585 | 4,017.00 | 4,445 |
| 22 | 234 | 1,898 | 2,665.00 | 3,637 |
| 23 | 210 | 434 | 1,393.00 | 2,070 |

## Field presence (% of rows)

| trip_id | route_id | start_time | speed | bearing | vehicle_ts | label |
|---|---|---|---|---|---|---|
| 100.00 | 100.00 | 100.00 | 100.00 | 0.00 | 100.00 | 100.00 |

## Data quality (cleaning-rule inputs)

| rows | pct_zero_or_null | pct_outside_ncr | dup_vehicle_in_same_snapshot | pct_repeated_fix | pct_stale_over_5min | pct_vehicle_ts_in_future |
|---|---|---|---|---|---|---|
| 6,885,947 | 0.00 | 0.00 | 0 | 27.84 | 2.27 | 0.01 |

## Latency: feed_ts − vehicle_ts (s), distinct fixes only

| p50 | p90 | p99 | max |
|---|---|---|---|
| 13.00 | 47.00 | 152.00 | 898 |

## Per-vehicle reporting interval (s between distinct GPS fixes)

| p10 | p50 | p90 | p99 | pct_gaps_over_5min |
|---|---|---|---|---|
| 22.00 | 33.00 | 60.00 | 1,133.00 | 1.24 |

## Speed (m/s per the GTFS-RT spec)

| pct_zero | p50 | p90 | p99 | max | rows_over_100kmph |
|---|---|---|---|---|---|
| 21.70 | 6.55 | 18.90 | 31.47 | 55.28 | 127,023 |

## Trip descriptors

| schedule_relationship | rows | pct_tripid_is_route_hh_mm_n | pct_tripid_hhmm_eq_start_time |
|---|---|---|---|
| ADDED | 6,885,947 | 100.00 | 64.38 |

## Vehicle registration prefixes (top 10)

| prefix | vehicles |
|---|---|
| DL51EV | 1,190 |
| DL1PD5 | 886 |
| DL1PD9 | 871 |
| DL1PD8 | 848 |
| DL1PD7 | 783 |
| DL1PD4 | 751 |
| DL51GD | 665 |
| DL1PD6 | 432 |
| DL1PE0 | 222 |

## Busiest routes (distinct vehicles seen)

| route_id | vehicles | trips |
|---|---|---|
| 2229 | 174 | 287 |
| 2232 | 171 | 249 |
| 3475 | 170 | 322 |
| 3476 | 158 | 287 |
| 3147 | 127 | 192 |
| 2372 | 125 | 234 |
| 3677 | 124 | 185 |
| 3691 | 121 | 306 |
| 2048 | 113 | 238 |
| 2373 | 109 | 224 |
