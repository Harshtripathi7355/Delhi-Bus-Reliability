# What the data says about Delhi's cluster buses

Measured from the live GPS feed, not from a timetable. Every number here comes from the pipeline in
this repository and can be reproduced with the commands in the README. Read
[data_profile.md](data_profile.md) first for what the feed does and does not contain.

**The window:** one service day, 2026-12-14, about 12 hours from 14:30 to 02:30 IST, recorded on a
laptop and in a cloud session and merged. **3.49M** distinct GPS fixes, **6,195** vehicles.

**What was measured:** 980 route directions had a path consistent enough to measure along. Of those,
**682 physical routes** had enough buses passing enough points to score, giving **451,390 measured
headways** at **36,052** route-point-time-band combinations.

---

## 1. The wait is 1.7 times longer than the same buses, evenly spaced

This is the finding. For a passenger who turns up at a random moment, the wait is

> **AWT = Σh² / (2 Σh)**

where `h` are the gaps between buses. If buses were perfectly evenly spaced, this would come to
exactly half the average gap. It never does.

| | minutes |
|---|---|
| Wait if the same buses were evenly spaced | **10.6** |
| Wait actually measured | **18.3** |
| **Ratio** | **1.66** (quartiles 1.42 – 1.94) |

The ratio is provably at least 1.0 and reaches 1.0 only when every gap is identical, so this is a
clean measure of unevenness with nothing to argue about. Half the route-points in Delhi are at 1.66
or worse.

**At 21.4% of route-points the expected wait is longer than the entire average gap between buses.**
A route advertising "a bus every 20 minutes" leaves the average passenger waiting more than 20.

## 2. One gap in nine is under two minutes; one in four is over half an hour

The same 503,916 measured gaps, on the same routes:

| | gap between one bus and the next |
|---|---|
| 10th percentile | 1.8 min |
| median | 14.3 min |
| mean | 22.2 min |
| 90th percentile | 54.4 min |
| **under 2 minutes** | **11.2%** |
| **over 30 minutes** | **26.6%** |

That is the whole problem in one table. The buses exist — 11% of the time two of them arrive within
two minutes of each other — but they arrive together, and then nothing comes for half an hour.

## 3. Night service is no more even than the evening peak

Traffic is the usual explanation for bunching, so unevenness should ease once the roads clear. It
does not.

| time of day | unevenness (AWT ÷ even-service wait) | wait measured | average gap |
|---|---|---|---|
| Evening peak (16–21) | 1.64 | 19.8 min | 24.0 min |
| **Night (21–04)** | **1.72** | 15.2 min | 17.7 min |
| Midday (11–16) | 1.63 | 5.5 min | 6.7 min |

Night is the *least* even band of the three. Across the 305 routes measured in both bands the median
wait barely moves between peak (16.6 min) and night (15.7 min), and bunching is 15.3% against 14.0%.
Whatever is spacing these buses badly is not only traffic.

## 4. Bunching does not build up along the route

Textbook bus bunching grows with distance: a bus that falls behind picks up more passengers, falls
further behind, and the one behind catches it up. Delhi's evening peak does not show that shape.

| km from the start of the route | bunched % | long gaps % | wait |
|---|---|---|---|
| 0–5 | 12.5 | 23.4 | 22.9 min |
| 5–10 | 14.5 | 20.7 | 22.3 min |
| 10–15 | 15.5 | 20.8 | 22.4 min |
| 15–20 | 15.1 | 21.4 | 23.0 min |
| 20–25 | 15.0 | 22.7 | 23.3 min |
| 25–30 | 14.6 | 24.1 | 23.5 min |
| 30+ | 13.9 | 22.8 | 23.1 min |

Flat from end to end. Buses are not drifting out of line as they go: **they are already unevenly
spaced when they set out.** That points at how departures are dispatched rather than at what happens
to buses in traffic, and it matters, because the fix for the first is cheaper than the fix for the
second.

## 5. The worst and the best routes are far apart

Evening peak, routes with at least 200 measured gaps.

**Hardest to wait for**

| route | gaps measured | buses | average gap | wait | bunched % |
|---|---|---|---|---|---|
| 1828 | 389 | 6 | 36.5 min | **42.4 min** | 26.2 |
| 2124 | 227 | 8 | 28.3 min | **40.2 min** | 40.1 |
| 1673 | 353 | 8 | 30.0 min | **39.7 min** | 26.9 |
| 168 | 238 | 9 | 23.7 min | 32.2 min | 23.5 |
| 2123 | 475 | 9 | 23.0 min | 28.8 min | 25.1 |

**Easiest**

| route | gaps measured | buses | average gap | wait | bunched % |
|---|---|---|---|---|---|
| 641 | 1,119 | 32 | 8.0 min | **6.6 min** | 13.9 |
| 1725 | 782 | 17 | 10.4 min | 8.0 min | 14.2 |
| 837 | 237 | 14 | 13.0 min | 9.0 min | 12.7 |
| 3013 | 544 | 10 | 14.0 min | 9.3 min | 13.8 |
| 3020 | 314 | 5 | 20.0 min | 12.8 min | 3.2 |

Route 2124 is the clearest case: buses come every 28 minutes on average, 40% of them in pairs, so the
wait works out at 40 minutes — longer than the average gap itself.

Route ids are the feed's own. An odd id and the next even id are the two directions of one route
(see [data_profile.md](data_profile.md)).

---

## What these numbers are not

- **Not punctuality.** The feed carries no timetable, so nothing here says a bus was late. Bunching
  and gaps are measured against each route's *own* typical spacing that hour.
- **Not all of Delhi.** The feed carries cluster buses. DTC buses are listed as coming later.
- **One day.** A single day's traffic, weather or protest moves these numbers. Everything here should
  be rerun over a longer recording before it is quoted as typical. The pipeline is built to do that:
  the same commands run over however many days are on disk.
- **Reference points, not stops.** Points every 500 m along the route stand in for bus stops, which
  the feed does not carry. A point may sit between two real stops, so these are waits along the route
  rather than waits at a named stop.
- **A bus seen is not a bus in service.** At 02:00 IST, 85% of vehicles in the feed moved under 500 m
  in the hour: they are parked and still transmitting. Service counts here use movement, not presence.
