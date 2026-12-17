# What the data says about Delhi's cluster buses

> **Stale as of 2026-12-17.** The static GTFS feed arrived and the route identity changed under these numbers; they were computed while unrelated routes were being averaged together. See [route_identity.md](route_identity.md) and the table at the top of [NEXT_SESSION.md](NEXT_SESSION.md) for the current figures.

Measured from the live GPS feed, not from a timetable. Every number here comes from the pipeline in
this repository and can be reproduced with the commands in the README. Read
[data_profile.md](data_profile.md) first for what the feed does and does not contain.

**The window:** 18 hours of feed, in two stretches. 2026-12-14, 15:30–02:30 IST, recorded in a cloud
session; and 2026-12-17, 00:37–05:30 IST, recorded on a laptop. **3.64M** distinct GPS fixes,
**6,249** vehicles, **51,599** trips. Daytime and peak-hour numbers come from the first stretch
alone; the second adds to the overnight picture.

**What was measured:** 986 route directions had a path consistent enough to measure along. Of those,
**675 physical routes** had enough buses passing enough points to score, giving **480,038 measured
headways** at **34,104** route-point-time-band combinations. Reference points where the route path
passes close to itself are excluded, because a position there cannot be placed on one strand or the
other; see [validation.md](validation.md).

---

## 1. The wait is 1.65 times longer than the same buses, evenly spaced

This is the finding. For a passenger who turns up at a random moment, the wait is

> **AWT = Σh² / (2 Σh)**

where `h` are the gaps between buses. If buses were perfectly evenly spaced, this would come to
exactly half the average gap. It never does.

| | minutes |
|---|---|
| Wait if the same buses were evenly spaced | **10.5** |
| Wait actually measured | **18.2** |
| **Ratio** | **1.65** (quartiles 1.42 – 1.93) |

The ratio is provably at least 1.0 and reaches 1.0 only when every gap is identical, so this is a
clean measure of unevenness with nothing to argue about. Half the route-points in Delhi are at 1.65
or worse.

**At 21.1% of route-points the expected wait is longer than the entire average gap between buses.**
A route advertising "a bus every 20 minutes" leaves the average passenger waiting more than 20.

## 2. One gap in nine is under two minutes; one in four is over half an hour

The same 480,038 measured gaps, on the same routes:

| | gap between one bus and the next |
|---|---|
| 10th percentile | 1.8 min |
| median | 14.3 min |
| mean | 22.2 min |
| 90th percentile | 54.2 min |
| **under 2 minutes** | **11.1%** |
| **over 30 minutes** | **26.6%** |

That is the whole problem in one table. The buses exist — 11% of the time two of them arrive within
two minutes of each other — but they arrive together, and then nothing comes for half an hour.

## 3. Night service is no more even than the evening peak

Traffic is the usual explanation for bunching, so unevenness should ease once the roads clear. It
does not.

| time of day | unevenness (AWT ÷ even-service wait) | wait measured | average gap | points |
|---|---|---|---|---|
| Evening peak (16–21) | 1.64 | 19.7 min | 24.0 min | 24,581 |
| **Night (21–04)** | **1.71** | 15.0 min | 17.7 min | 8,106 |
| Midday (11–16) | 1.62 | 5.5 min | 6.9 min | 1,417 |

Night is the *least* even band of the three. Across the 282 routes measured in both bands the median
wait barely moves between peak (16.1 min) and night (15.3 min), and bunching is 11.3% at night
against 10.7% in the peak. Whatever is spacing these buses badly is not only traffic.

Midday rests on far fewer points than the other two bands, because the recording windows caught only
the tail of one midday. Treat that row as indicative.

## 4. Bunching does not build up along the route

Textbook bus bunching grows with distance: a bus that falls behind picks up more passengers, falls
further behind, and the one behind catches it up. Delhi's evening peak does not show that shape.

| km from the start of the route | gaps measured | bunched % | long gaps % | wait |
|---|---|---|---|---|
| 0–5 | 70,293 | 9.8 | 26.4 | 19.2 min |
| 5–10 | 78,499 | 11.1 | 25.4 | 19.5 min |
| 10–15 | 66,780 | 11.6 | 25.3 | 20.3 min |
| 15–20 | 50,032 | 10.7 | 27.3 | 20.0 min |
| 20–25 | 33,818 | 11.0 | 28.3 | 20.0 min |
| 25–30 | 21,033 | 10.9 | 29.0 | 20.5 min |
| 30+ | 19,001 | 9.0 | 32.4 | 19.2 min |

Flat from end to end: bunching moves by under two points across 30 km, and the wait by one minute.
Buses are not drifting out of line as they go — **they are already unevenly spaced when they set
out.** That points at how departures are dispatched rather than at what happens to buses in traffic,
and it matters, because the fix for the first is cheaper than the fix for the second.

The one thing that does drift is long gaps, 26.4% in the first 5 km rising to 32.4% past 30 km. Few
routes run that far, so this compares different routes, not different parts of the same route.

## 5. The worst and the best routes are far apart

Evening peak of 2026-12-14, routes with at least 200 measured gaps.

**Hardest to wait for**

| route | gaps measured | buses | average gap | wait | bunched % |
|---|---|---|---|---|---|
| 4044 | 400 | 6 | 51.2 min | **44.1 min** | 0.5 |
| 1828 | 372 | 6 | 36.2 min | **42.4 min** | 26.3 |
| 101 | 216 | 6 | 45.0 min | **41.7 min** | 26.9 |
| 831 | 275 | 5 | 72.8 min | 40.9 min | 35.3 |
| 2717 | 504 | 8 | 38.1 min | 40.3 min | 13.3 |

**Easiest**

| route | gaps measured | buses | average gap | wait | bunched % |
|---|---|---|---|---|---|
| 1407 | 1,280 | 23 | 4.4 min | **5.4 min** | 14.9 |
| 2252 | 1,266 | 27 | 3.7 min | 6.3 min | 17.1 |
| 2251 | 1,196 | 28 | 3.9 min | 6.3 min | 15.5 |
| 641 | 1,119 | 32 | 8.0 min | 6.6 min | 13.9 |
| 3365 | 331 | 5 | 5.2 min | 6.8 min | 13.3 |

The two lists differ in one obvious way: the easiest routes run 23 to 32 buses, the hardest run five
or six. Route 4044 is the interesting one, because almost none of its buses bunch — 0.5% — and the
wait is still 44 minutes. With six buses on a route whose gaps average 51 minutes, there is nothing
to bunch. Route 831 is the opposite: a 73-minute average gap and a third of its buses arriving in
pairs.

Route ids are the feed's own. An odd id and the next even id are the two directions of one route, so
2251 and 2252 are one physical route measured both ways (see [data_profile.md](data_profile.md)).

---

## What these numbers are not

- **Not punctuality.** The feed carries no timetable, so nothing here says a bus was late. Bunching
  and gaps are measured against each route's *own* typical spacing that hour.
- **Not all of Delhi.** The feed carries cluster buses. DTC buses are listed as coming later.
- **Eighteen hours, not a week.** Two stretches, one of them overnight. A single day's traffic,
  weather or protest moves these numbers, and no number here has been seen twice in the same time
  band. Everything should be rerun over a longer recording before it is quoted as typical. The
  pipeline is built to do that: the same commands run over however many days are on disk.
- **Reference points, not stops.** Points every 500 m along the route stand in for bus stops, which
  the feed does not carry. A point may sit between two real stops, so these are waits along the route
  rather than waits at a named stop.
- **A bus seen is not a bus in service.** At 02:00 IST, 91% of vehicles in the feed moved under 500 m
  in the hour: they are parked and still transmitting. Service counts here use movement, not presence.
