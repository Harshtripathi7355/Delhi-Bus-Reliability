# What the Delhi GTFS-RT feed actually contains

Findings from profiling the recorded feed.

**Data behind this page:** **36.5 hours of feed** across three service days (the project's service
date runs 04:00 to 04:00 IST), merged and deduped into the silver layer: **6,479,026 distinct GPS
fixes**, 6,649 vehicles, 2,603 route ids, 112,351 trips, 0.249% rejected, each fix sent 1.63 times
on average.

| service date | hours recorded | window (IST) |
|---|---|---|
| 2026-12-14 | 11.6 | 14:54 → 02:28 |
| 2026-12-16 | 3.6 | 00:22 → 03:59 |
| 2026-12-17 | 21.0 | 04:00 → 01:01 |
| 2026-12-18 | 0.3 | 11:15 → 11:33 |

The recording is not continuous: it stops whenever the laptop sleeps. 2026-12-17 has gaps through
the late morning and afternoon, and the machine slept from about 00:50 to 11:15 on 2026-12-18,
costing roughly ten hours. All five time bands have data; the night has now been seen on three
separate days and the evening peak on two, which is what makes
[repeatability.md](repeatability.md) possible at all.

Generated tables live in [data_profile_rt.md](data_profile_rt.md) (raw feed) and
[data_profile_trips.md](data_profile_trips.md) (trips and routes); rerun them with
`python -m analytics.profile_rt` and `python -m analytics.profile_trips`. This page is the reading
of those numbers.

---

## 1. The feed carries no schedule. This is the finding that shapes the project.

Every trip in the feed has `schedule_relationship = ADDED` — 100% of rows, with no exceptions
across all 112,351 trips. In GTFS-Realtime, `ADDED` means "this trip is not in the static schedule".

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

So the project ships an **observed-reliability** report card. The static feed arrived on
2026-12-17 and, against expectation, **did not** unlock the schedule-relative metrics: its
timetable cannot be joined to what the buses did. Only 6.6% of observed trips start at a time the
schedule lists for their route, and the nearest scheduled start is a median 5 minutes away. With a
median 21 scheduled trips per route per day that is signal rather than coincidence, but it is not a
key, and assigning trips to schedule slots on nearest start time would be exactly the kind of
unfalsifiable inference section 2 is about. EWT, OTP and ghost trips remain uncomputed.

## 2. `route_id` is a direction — and the pairing cannot be inferred

Route ids are numeric, and the two directions of one physical route are two different ids. The feed
says nothing about which. Profiling established the *first* half of that correctly and then drew a
wrong conclusion from it, which is worth leaving on the record.

**What profiling got right.** Sibling ids really do run the same corridor in reverse. For the ten
busiest apparent pairs, the average start-to-end displacement of a trip points the opposite way on
both latitude and longitude, and the two corridors' midpoints sit 0.1–4.2 km apart. Route 2203
averages +0.095° latitude and +0.097° longitude per trip while 2204 averages −0.089° and −0.098°.
Across all 401 pairs with enough trips to compare, 76.3% are opposed on both axes and 92.3% on at
least one. A single bus's day shows the same thing — out and back, out and back:

| trip | route_id | from | to |
|---|---|---|---|
| 2089_13_25_360 | 2089 | 15:06 | 17:05 |
| 2090_17_06_1397 | **2090** | 17:06 | 19:34 |
| 2089_19_35_8514 | 2089 | 19:35 | 20:03 |
| 2090_20_04_1850 | **2090** | 20:04 | 21:02 |

**What profiling got wrong.** From "ids come in pairs" it inferred *which* ids pair, arithmetically:
`route_pair = (route_id + 1) / 2`, `direction = route_id % 2`. The static feed, which arrived on
2026-12-17, shows the arithmetic does not hold. 102A's two directions are ids **1 and 4**:

```
DIMTS,1,102ADOWN,...   Rohini Sec 22 Terminal to Azadpur Terminal
DIMTS,4,102AUP,...     Azadpur Terminal to Rohini Sec 22 Terminal
```

Across all named UP/DOWN pairs the id difference is 1 for 1,031 of them — which is why the pattern
looked universal — but 3 for 87 pairs, 5 for 18, and other values beyond. Ids are not contiguous.
Worse, `CAST((route_id + 1) / 2 AS INT)` **rounds** in DuckDB rather than truncating, so ids 6, 7
and 8 all collapsed into one group. Of the 2,103 groups the expression produced, **470 mixed
genuinely different routes** and 115 mixed an UP working with a DOWN one.

The cost is measured in [route_identity.md](route_identity.md): route paths built from merged
groups were wrong eight times as often as the rest, and two thirds of all badly wrong paths came
from them.

**The lesson, not just the correction.** The pairing evidence above was real, reproducible, and
pointed the right way. What made it dangerous was that *no observation in the feed could have
falsified the arithmetic* — every check available used the same inference it was meant to test.
A structural assumption that cannot be falsified by the data it governs needs an outside source
before it is built on, not stronger internal evidence.

**Consequence.** Group by the static feed's `route_id`, which is already one direction of one named
working, and carry `route_key` (the bus number both directions share) for labelling. 97.77% of
observed fixes are on a route the static feed names; the remaining 201 observed route ids are not in
it and are excluded rather than guessed at.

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
  rows and is the first thing the silver layer does. Overall it is 1.64x. The rate is not constant:
  about 1.4x by day and 2.4x overnight, because a parked bus keeps retransmitting one fix for as
  long as it stands still.
- **A trip belongs to exactly one vehicle within a service date — but trip ids repeat across
  days.** Of 112,351 trip ids, exactly one carries two vehicles: `3415_22_47_398`, driven by
  DL1PD8172 on 12-14 and DL1PE0260 on 12-17. The id decodes as route 3415 departing 22:47, so it
  comes back every evening on whichever bus is rostered. Within one service date the maximum is
  still 1. **Anything that groups by trip must group by `(service_date, trip_id)`**; `crossings.py`
  and `validate_interpolation.py` grouped on the id alone until 2026-12-18, which spliced those two
  evenings into one trajectory. Expect this to bite harder as days accumulate: with one collision
  in 112,351 trips it was invisible, and it will not stay that way.
- **Median trip span is 28 minutes**, p90 is 122 minutes. The longest is 683 minutes, which is not a
  real trip: some trip ids are never closed. Trips need a sanity cap before being used.
- **Data quality is good, and holds as the record grows.** Of 6.48M fixes only **0.249%** are
  rejected: 11,858 stale (fix older than 5 minutes), 3,079 GPS jumps (implied speed over
  120 km/h), 1,128 with a vehicle timestamp in the future and 49 outside the service box. No zero
  coordinates and no duplicate vehicles within a snapshot. The rate was 0.292% at 3.64M fixes and
  0.281% at 6.06M, so nothing has degraded as the record has nearly doubled.
- **The geofence was rejecting real buses until 2026-12-18.** Its northern edge sat below the
  operator's own northernmost stop, so fixes on the Karnal interstate working counted as GPS error:
  "outside the service box" fell from 2,550 to 49 when the bound was corrected. A filter like this
  fails silently by construction -- there is no error and nothing in a log, only numbers that are
  quietly missing -- so its bounds are now derived from the extent of the static feed's stops and
  checked by `tests/test_geofence.py`. The remaining 49 are the genuine article: fixes a long way
  from anywhere the operator runs.
- **Feed latency is low.** `feed_ts − vehicle_ts` is 13 s at p50 and 33 s at p90.
- **Only cluster buses.** The portal says DTC buses are coming "soon", so coverage is partial. Vehicle
  registrations are overwhelmingly `DL1PD*` and `DL51*` series.

## 6. What this means for the build

1. Group reliability by the **static feed's `route_id`**, one direction of one named working. Do
   not infer the direction pairing from the realtime id — section 2.
2. **Derive speed and movement from positions.** Treat `speed_mps` as untrusted.
3. **Filter to moving vehicles** before counting service.
4. Ship **observed** metrics (headway, AWT, bunching). Do not add EWT, OTP or ghost trips: the
   static schedule does not join well enough to support them — section 1.
5. Stops are not in the realtime feed, so they come from the static feed: all 6,862 are placed on
   the official paths by `analytics/route_stops.py` and arrivals are timed past them. The 500 m
   reference points that stood in for them remain only as a fallback, for the handful of routes
   whose scheduled stop order disagrees with their own shape.
6. **Route paths come from the static feed's `shapes.txt`**, not from observed trajectories. The
   derived geometry is kept for the routes the static feed does not name, and as the only
   independent check on the official shapes.
