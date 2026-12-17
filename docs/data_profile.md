# What the Delhi GTFS-RT feed actually contains

> **Stale as of 2026-12-17.** The static GTFS feed arrived and the route identity changed under these numbers; they were computed while unrelated routes were being averaged together. See [route_identity.md](route_identity.md) and the table at the top of [NEXT_SESSION.md](NEXT_SESSION.md) for the current figures.

Findings from profiling the recorded feed. Generated tables live in
[data_profile_rt.md](data_profile_rt.md) (raw feed) and [data_profile_trips.md](data_profile_trips.md)
(trips and routes); rerun them with `python -m analytics.profile_rt` and
`python -m analytics.profile_trips`. This page is the reading of those numbers.

**Data behind this page:** 18 hours of feed in two stretches — 2026-12-14 15:07–02:30 IST (laptop
recorder plus a Claude cloud session) and 2026-12-17 00:37–05:30 IST (laptop) — merged and deduped
into the silver layer: **3,637,375 distinct GPS fixes**, 6,249 vehicles, 2,448 route ids,
51,599 trips. The daytime hours come from the first stretch only.

---

## 1. The feed carries no schedule. This is the finding that shapes the project.

Every trip in the feed has `schedule_relationship = ADDED` — 100% of rows, with no exceptions
across all 51,599 trips. In GTFS-Realtime, `ADDED` means "this trip is not in the static schedule".

The `start_time` field looks like a planned departure, but it is not. Comparing each trip's
`start_time` with the moment the trip was first seen in the feed:

| p5 | p25 | p50 | p75 | p95 | within 1 min |
|---|---|---|---|---|---|
| −131 s | −22 s | **−14 s** | +17 s | +1,953 s | **71.1%** |

A planned time would sit minutes or hours before the bus appears. A median of 13 seconds means
the trip record is **created as the bus starts moving**. `start_time` is an observation, not a plan.
(The p95 of +1,953 s is an artefact of recording: trips already running when recording began are
first seen late.)

**Consequence.** These metrics **cannot** be computed from the realtime feed alone, because each
needs a schedule to compare against:

- Excess Wait Time (EWT), since it needs Scheduled Wait Time
- On-time performance
- Unobserved ("ghost") trips, since there is no list of trips that *should* have run

These metrics **can** be computed from the realtime feed alone:

- Actual headways between buses at a point on a route
- Average Wait Time (AWT) — what a passenger arriving at random actually waits
- Bunching and gaps, measured against the route's own typical headway for that hour
- Buses actually in service, by route and hour
- Real running speed, and therefore journey time

So the project ships an **observed-reliability** report card now, and adds the schedule-relative
metrics (EWT, OTP, ghost trips) when static GTFS is loaded. Static GTFS is still needed, and is
still worth getting, but it is no longer a blocker for the headline product.

## 2. `route_id` is a direction, and ids come in pairs

Route ids are numeric and come in **(odd, odd+1) sibling pairs**: 77.6% of the 2,444 numeric route
ids have such a sibling. A sibling pair is the **two directions of one physical route**.

Evidence: for the ten busiest pairs, the average start-to-end displacement of a trip points the
**opposite way on both latitude and longitude** for the two ids, and the two corridors' midpoints
sit 0.1–4.2 km apart — the same corridor, travelled in reverse. For example route 2203 averages
+0.095° latitude and +0.097° longitude per trip while 2204 averages −0.089° and −0.098°. Across all
401 pairs with enough trips to compare, 76.3% are opposed on both axes and 92.3% on at least one.

A vehicle's day confirms it. One bus ran:

| trip | route_id | from | to |
|---|---|---|---|
| 2089_13_25_360 | 2089 | 15:06 | 17:05 |
| 2090_17_06_1397 | **2090** | 17:06 | 19:34 |
| 2089_19_35_8514 | 2089 | 19:35 | 20:03 |
| 2090_20_04_1850 | **2090** | 20:04 | 21:02 |

Out and back, out and back. So a bus reporting "3.77 route ids a day" (the average) is normally
serving **two physical routes**, not four.

**Consequence.** The report card should group by physical route `(route_id + 1) / 2` and keep
direction `route_id % 2` as the second dimension. Reporting 2,448 "routes" would double-count.

## 3. The `speed` field is unusable: it moves opposite to reality

The GTFS-RT spec says `speed` is metres per second. Taken that way the feed's median works out to
about 20 km/h, which looks plausible — but it is wrong, and the direction of the error gives it away.

Bucketing fixes by the speed **implied by consecutive positions** (distance over time, the ground
truth) and looking at what the feed reported for those same fixes:

| real speed (km/h) | feed's `speed` (m/s) |
|---|---|
| 0.1 | 13.41 |
| 0.8 | 16.54 |
| 2.7 | 14.86 |
| 8.2 | 10.91 |
| 16.0 | 7.68 |
| 24.5 | 5.45 |
| 36.1 | 3.39 |

Monotonic above walking pace, and **backwards**: the faster the bus is really moving, the lower the
number the feed reports. Only the bottom bucket breaks the run, and it is almost all parked buses,
for which the feed reports a flat zero. Correlation with real movement is **−0.50** across the whole
recording. It is not a constant per trip either (93% of values within a trip are
distinct), so it is not a trip-level average.

The hourly view makes the consequence obvious:

| IST hour | feed `speed` × 3.6 | derived from positions |
|---|---|---|
| 15:00 | 35.3 km/h | 12.3 km/h |
| 17:00 | 39.0 | 9.3 |
| **18:00** | **42.9** | **6.7** |
| 19:00 | 44.2 | 6.8 |
| 22:00 | 26.6 | 15.5 |

The derived figures are exactly what Delhi looks like: buses crawling at about 7 km/h through the
evening peak and clearing to 15 km/h late at night. The feed's own field claims buses go *fastest*
at 19:00, at 44 km/h, which no Delhi bus does in peak traffic.

**Consequence.** `speed_mps` is kept in the data but never used in a metric. All speed and journey
time comes from consecutive positions. The one thing the field gets right is zero: it reports 0 for
parked buses, which is why 7.8% of fixes are exactly zero.

## 4. A vehicle in the feed is not a bus in service

At night most vehicles in the feed are parked but still transmitting:

| IST hour | vehicle-hours | share that moved < 500 m | median km in the hour |
|---|---|---|---|
| 00:00 | 2,031 | 78.1% | 0.04 |
| 01:00 | 1,872 | 89.6% | 0.01 |
| 02:00 | 1,623 | 91.4% | 0.00 |
| 18:00 | 5,650 | 4.2% | 10.68 |

So "5,500 buses in the feed" is not "5,500 buses running". Counting service needs a movement filter,
not a presence count. By day the feed is clean: at 18:00 only 4.2% of vehicle-hours are stationary,
and the median bus covers 10.7 km in the hour.

Buses in service peak at about **5,665 distinct vehicles** in the 19:00 IST hour and fall to a few
hundred after midnight.

## 5. Feed mechanics worth knowing

- **Each GPS fix is sent about 1.5 times.** The feed refreshes every ~24 s but a bus reports every
  ~33 s, so the same `(vehicle_id, vehicle_ts)` reappears. Deduping on that pair removes 32% of raw
  rows and is the first thing the silver layer does. The rate is not constant: 1.4x by day and 2.4x
  overnight, because a parked bus keeps retransmitting one fix for as long as it stands still.
- **A trip belongs to exactly one vehicle.** Across 51,301 trips, the maximum vehicles per trip is 1.
- **Median trip span is 28 minutes**, p90 is 122 minutes. The longest is 683 minutes, which is not a
  real trip: some trip ids are never closed. Trips need a sanity cap before being used.
- **Data quality is good.** Of 3.64M fixes only 0.292% are rejected: 6,801 stale (fix older than
  5 minutes), 1,701 outside the NCR box, 1,431 GPS jumps (implied speed over 120 km/h) and 676 with
  a vehicle timestamp in the future. No zero coordinates and no duplicate vehicles within a snapshot.
- **Feed latency is low.** `feed_ts − vehicle_ts` is 13 s at p50 and 33 s at p90.
- **Only cluster buses.** The portal says DTC buses are coming "soon", so coverage is partial. Vehicle
  registrations are overwhelmingly `DL1PD*` and `DL51*` series.

## 6. What this means for the build

1. Group reliability by **physical route** (`(route_id + 1) / 2`) and direction, not by `route_id`.
2. **Derive speed and movement from positions.** Treat `speed_mps` as untrusted.
3. **Filter to moving vehicles** before counting service.
4. Ship **observed** metrics (headway, AWT, bunching) first; add schedule-relative metrics
   (EWT, OTP, ghost trips) once static GTFS is loaded.
5. Stops are not in the feed. Either load static GTFS stops, or infer stop locations from where
   buses of a route repeatedly dwell. Both paths need the arrival-inference work in Phase 3.
