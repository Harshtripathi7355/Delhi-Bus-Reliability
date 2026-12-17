# What the data says about Delhi's cluster buses

Rebuilt 2026-12-17 on **29 hours** of recorded GTFS-RT across three service days, with the static
feed's route identity and the operator's own route shapes. Every number comes from
`mart_route_reliability`, `mart_point_wait` and `fct_headways`.

Routes are named as they are printed on the bus — `764DOWN`, `433BUP` — because the static feed
names them. Earlier versions of this document labelled routes by arithmetic on the realtime id,
which merged unrelated routes; [route_identity.md](route_identity.md) explains what that cost.

**Coverage:** 958 route directions scored across 575 distinct bus numbers, from **645,416 measured
headways** at the **real stops** of 1,866 official route paths — 4,870 named stops carry enough
traffic to score. All five time bands have data for the first time: the morning peak arrived on
2026-12-17 and had been entirely absent.

## 1. The wait is twice what evenly spaced buses would deliver

Average Wait Time across all scored route directions is **16.7 minutes**, against a typical headway
of **16.7 minutes**.

Evenly spaced, a passenger arriving at random would wait half the headway — 8.4 minutes. They wait
**2.0×** that.

Said precisely: **none of that doubling is the timetable's fault.** It is measured against each
route's *own* observed typical gap, not against a schedule. A route running every 20 minutes on
average, perfectly evenly, scores 1.0. The excess is unevenness alone.

## 2. Unevenness rises through the day and peaks at night

This is the clearest pattern in the data, and it only became visible once a morning was recorded.

| time band | route directions | headways | AWT | typical gap | **unevenness** | bunched | gaps |
|---|---|---|---|---|---|---|---|
| Early (04–07) | 261 | 46,420 | 11.1 min | 13.3 min | **1.67×** | 13.3% | 17.4% |
| Morning peak (07–11) | 379 | 77,394 | 11.4 min | 12.8 min | **1.78×** | 13.4% | 19.9% |
| Midday (11–16) | 120 | 14,420 | 6.2 min | 6.9 min | **1.80×** | 13.3% | 19.6% |
| Evening peak (16–21) | 806 | 403,076 | 19.3 min | 19.7 min | **1.96×** | 14.2% | 20.7% |
| Night (21–04) | 425 | 104,106 | 19.6 min | 16.6 min | **2.36×** | 15.4% | 23.7% |

Monotonic, from 1.67× at dawn to 2.36× at night. The night is 40% more uneven than the early
morning, and it is the only band where the wait (19.6 min) exceeds the typical gap (16.7 min)
outright.

**This kills the obvious explanation.** Bunching is usually blamed on traffic: a bus caught in
congestion falls behind, picks up the queue of waiting passengers, falls further behind. If that
were the main mechanism here, the evening peak would be the worst band and the empty roads of
01:00 the best. The opposite is true. Whatever drives unevenness on Delhi's cluster buses survives
the roads emptying, and gets worse.

Two candidates the feed cannot distinguish between: dispatch discipline loosening as supervision
thins out overnight, and the arithmetic of thin service — on a route running six buses an hour, one
bus leaving a terminal five minutes late is a far larger share of the headway than at peak. The
second would be the innocent explanation, and the data leans against it being the whole story:
midday has the *shortest* gaps of any band (6.9 min) and is still 1.81×.

## 3. One gap in nine is under two minutes; more than one in four is over half an hour

Of 813,332 headways measured at stops:

| gap between buses | share |
|---|---|
| under 2 minutes | 10.9% |
| median | 14.6 min |
| over 30 minutes | 26.9% |

Those two ends are the same phenomenon. A bus arriving 90 seconds behind another is not extra
service; it is a bus that should have been filling one of the 26.9% of gaps longer than half an
hour.

## 4. At nearly a quarter of stops, the wait is worse than the average gap

At **23.4%** of route stops, Average Wait Time exceeds the *mean* headway at that same stop — not
half of it, the whole of it.

That is the arithmetic of bunching made concrete. More people are waiting during a long gap than a
short one, so long gaps dominate what is experienced. A route promising "every 15 minutes" can
deliver a 20-minute average wait at nearly one stop in four without a single bus being late.

## 5. The spread between routes is eightfold, and hides two different failures

Evening peak, route directions with at least 100 measured headways.

**Longest waits:**

| route | AWT | typical gap | bunched | gaps | headways |
|---|---|---|---|---|---|
| 433BUP | 46.0 min | 93.9 min | 16.3% | 0.0% | 135 |
| REWARI BUS STAND – DHAULA KUAN-DOWN | 44.1 min | 51.4 min | 0.5% | 23.3% | 399 |
| VASANT VIHAR METRO – CHHATARPUR METRO UP | 43.8 min | 11.7 min | 26.1% | 35.9% | 184 |
| 33AUP | 42.4 min | 36.1 min | 27.3% | 29.4% | 374 |
| 129DOWN | 42.0 min | 45.9 min | 23.6% | 16.8% | 208 |

**Shortest waits:**

| route | AWT | typical gap | bunched | headways |
|---|---|---|---|---|
| MC715UP | 5.4 min | 4.4 min | 15.2% | 1,234 |
| 78UP | 5.6 min | 4.5 min | 15.9% | 604 |
| 628STL-GHD-IDOWN | 6.1 min | 8.1 min | 15.6% | 946 |
| 825ASTLUP | 6.3 min | 4.9 min | 18.0% | 283 |
| 78DOWN | 6.5 min | 3.7 min | 17.8% | 1,396 |

Read together, the diagnosis differs by route:

- **433BUP** waits long because the service is *infrequent* — a 94-minute typical gap, almost no
  bunching. Nothing is going wrong operationally; there are not enough buses.
- **VASANT VIHAR – CHHATARPUR UP** is the opposite, and the more damning case: a typical gap of
  **11.7 minutes** turned into a **43.8-minute** wait. The buses are there. 26% arrive bunched and
  36% of gaps are long. Frequency is adequate; reliability is not.

Those need different fixes, and one score hides which is which. That is why the report card
publishes `typical_headway_min`, `bunching_pct` and `gap_pct` next to the score.

## 6. Does any of this repeat? Partly — and only in the evening

Full analysis in **[repeatability.md](repeatability.md)**. This is the check that decides how much
weight anything above can carry, and it is new: until 2026-12-17 no route had been observed twice
in the same time band.

Of 1,892 (route, band) cells thick enough to use, **577 were seen on more than one day**. For those:

- The typical route's wait moves **33%** of itself between days. A route reported at 20 minutes
  might be 17–23 minutes on any given day.
- The **ranking** holds better than the minutes do. Spearman correlation of route wait between
  2026-12-14 and 2026-12-17:

| time band | routes compared | Spearman |
|---|---|---|
| Evening peak (16–21) | 423 | **0.503** |
| Night (21–04) | 145 | **0.209** |

So the evening peak league table is reporting something real about routes — a route that waits
badly one evening tends to wait badly the next. **The night league table is not.** At ρ = 0.21 a
route's overnight position is mostly which night was recorded.

This lines up with section 2 and sharpens it: the night is both the **most uneven** band and the
**least reproducible** one. Those are consistent — service that is not run to a consistent pattern
will not produce a consistent ranking — but it means night figures should be read as "nights are
erratic", never as "this route is bad at night".

Every one of the eight least stable cells is a night cell. Every one of the most stable is an
evening peak cell.

## 7. Waits are now measured at named stops — and the arbitrary 500 m stand-in had been nearly right

Until the static feed arrived, waits were measured at reference points every 500 m along the route,
because the realtime feed carries no stops. The spacing was a guess: close enough to feel stop-like,
round enough to reason about.

Crossings are now measured at the real stops, placed on each route's official path by
`analytics/route_stops.py`. 1,856 of 1,866 routes switched over; the ten whose scheduled stop order
disagrees with their own shape still fall back to the 500 m points rather than being measured at
stops the geometry contradicts.

**The numbers barely moved**, which is the point:

| | 500 m points | real stops |
|---|---|---|
| reference points | 75,293 | 65,245 |
| median gap between them | 500 m (exact) | **492 m** |
| overall unevenness | 2.01× | **2.00×** |
| night unevenness | 2.35× | **2.36×** |
| gaps over 30 min | 27.3% | 26.9% |
| points where wait beats the mean gap | 23.1% | 23.4% |

Eight metres apart on median spacing, and every headline figure inside its own rounding. The guess
landed within 1.6% of real stop spacing, so the published numbers had been measured at very nearly
stop granularity all along.

Worth being clear about what that is: luck as much as judgement. Nothing in the realtime feed could
have told us the right spacing, and 200 m or 1 km would have been just as defensible at the time and
considerably wrong.

**What the switch does buy is a name.** "The longest evening wait on route 729UP is at Air Force HQ
/ Subroto Park" is a sentence someone can act on; "at km 7.5" is not. 4,870 stops now carry enough
traffic to score.

Two things also improved on the way:

- **Ambiguous points fell from 2.05% to 1.13%.** A real stop is less likely than an arbitrary point
  to sit where a route doubles back on itself — stops are placed where people wait, not in the
  middle of a flyover that passes under its own carriageway.
- The stops and the shapes are clearly from one survey: a stop sits a median **5 m** from its own
  route's line, not one of 65,245 lands more than 250 m away, and the scheduled stop order agrees
  with the geometry on **99.5%** of routes.

One caution the stop-level view introduces. A route carries plenty of headways, but a single stop
in a single time band carries a median of **8** — 60 at most. Route-level figures are solid;
stop-level ones are indicative, and the app's per-stop chart should be read as a shape along the
route rather than as a measurement of any one stop.

## What these numbers are not

- **Not schedule adherence.** Everything is measured against each route's own observed behaviour.
  Excess wait time and on-time performance are still not computed: only 6.6% of observed trips
  start when the schedule says, and the nearest scheduled start is a median 5 minutes away, which
  is not a usable key. See [route_identity.md](route_identity.md).
- **Not typical.** 29 hours over three December days, recording broken whenever the laptop slept.
  Two days is the most any time band has been seen. Weekly and seasonal effects are unmeasured.
- **Not stop-level.** Waits are measured at points every 500 m, not at stops. The static feed's
  6,862 stops are loaded (`stg_stops`) but not yet used for arrivals.
- **Not ground-truthed.** Nobody has stood at a stop with a notebook. The buses sit a median
  **10.5 m** from their official route path, so the positions are sound and the line is right —
  but no crossing *time* has been checked against a bus a human saw arrive.
- **Not all of Delhi.** Cluster buses only. DTC's own fleet is promised to the feed but absent.
- **Biased toward routes that behave.** The repeatability check excludes thin cells, and thin,
  infrequent routes are the ones most likely to be unstable.
