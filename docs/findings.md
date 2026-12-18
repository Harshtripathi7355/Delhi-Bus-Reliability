# What the data says about Delhi's cluster buses

Rebuilt 2026-12-18 on **36.5 hours** of recorded GTFS-RT across three service days, with the static
feed's route identity and the operator's own route shapes. Every number comes from
`mart_route_reliability`, `mart_point_wait` and `fct_headways`. The table in section 2 is generated
by `python -m analytics.headline` into [headline.md](headline.md); if the two ever disagree, that
file is right and this document is stale.

Routes are named as they are printed on the bus — `764DOWN`, `433BUP` — because the static feed
names them. Earlier versions of this document labelled routes by arithmetic on the realtime id,
which merged unrelated routes; [route_identity.md](route_identity.md) explains what that cost.

**Coverage:** 981 route directions scored across 587 distinct bus numbers, from **693,013 measured
headways** at the **real stops** of 1,861 official route paths — 4,889 stops carry enough traffic
to score, under 3,378 distinct names, because the two directions of a road usually share a name.
All five time bands have data.

## 1. The wait is twice what evenly spaced buses would deliver

Average Wait Time across all scored route directions is **17.3 minutes**, against a typical headway
of **17.7 minutes**.

Evenly spaced, a passenger arriving at random would wait half the headway — 8.8 minutes. They wait
**1.96×** that.

Said precisely: **none of that doubling is the timetable's fault.** It is measured against each
route's *own* observed typical gap, not against a schedule. A route running every 20 minutes on
average, perfectly evenly, scores 1.0. The excess is unevenness alone.

## 2. Unevenness rises through the day and peaks at night

This is the clearest pattern in the data, and it only became visible once a morning was recorded.

| time band | route directions | headways | AWT | typical gap | **unevenness** | bunched | gaps |
|---|---|---|---|---|---|---|---|
| Early (04–07) | 265 | 47,684 | 11.2 min | 13.3 min | **1.68×** | 13.2% | 17.3% |
| Morning peak (07–11) | 378 | 77,435 | 11.3 min | 12.7 min | **1.78×** | 13.4% | 19.9% |
| Midday (11–16) | 120 | 14,420 | 6.2 min | 6.8 min | **1.80×** | 13.3% | 19.6% |
| Evening peak (16–21) | 805 | 402,509 | 19.3 min | 19.7 min | **1.96×** | 14.2% | 20.7% |
| Night (21–04) | 473 | 150,965 | 20.8 min | 19.9 min | **2.09×** | 15.2% | 22.4% |

Monotonic, from 1.68× at dawn to 2.09× at night. The night is 24% more uneven than the early
morning, and it is the only band where the wait (20.8 min) exceeds the typical gap (19.9 min)
outright.

**The night figure has already moved once, and it is worth saying how.** On 29 hours of feed this
band read 2.36×. Four more recorded hours, all of them 17-Dec night, took its headways from 104,106
to 150,965 and the figure to 2.09× — still the worst band, but its lead over the evening peak is now
a third of what it was. The monotonic rise survived the resampling; the size of the night's excess
did not. Nothing else in the table moved by more than its own rounding, because nothing else got
meaningfully more data. Read the night row as the least settled number in this document.

**This kills the obvious explanation.** Bunching is usually blamed on traffic: a bus caught in
congestion falls behind, picks up the queue of waiting passengers, falls further behind. If that
were the main mechanism here, the evening peak would be the worst band and the empty roads of
01:00 the best. The opposite is true. Whatever drives unevenness on Delhi's cluster buses survives
the roads emptying, and gets worse.

Two candidates the feed cannot distinguish between: dispatch discipline loosening as supervision
thins out overnight, and the arithmetic of thin service — on a route running six buses an hour, one
bus leaving a terminal five minutes late is a far larger share of the headway than at peak. The
second would be the innocent explanation, and the data leans against it being the whole story:
midday has the *shortest* gaps of any band (6.8 min) and is still 1.80×.

## 3. One gap in nine is under two minutes; more than one in four is over half an hour

Of 858,318 headways measured at stops:

| gap between buses | share |
|---|---|
| under 2 minutes | 10.9% |
| median | 14.8 min |
| over 30 minutes | 27.2% |

Those two ends are the same phenomenon. A bus arriving 90 seconds behind another is not extra
service; it is a bus that should have been filling one of the 27.2% of gaps longer than half an
hour.

## 4. At nearly a quarter of stops, the wait is worse than the average gap

At **24.1%** of (stop, band, day) cells, Average Wait Time exceeds the *mean* headway at that same stop — not
half of it, the whole of it.

That is the arithmetic of bunching made concrete. More people are waiting during a long gap than a
short one, so long gaps dominate what is experienced. A route promising "every 15 minutes" can
deliver a 20-minute average wait at nearly one stop in four without a single bus being late.

## 5. The spread between routes is eightfold, and hides two different failures

Evening peak, one row per route direction **per day**, with at least 100 measured headways. The day
is part of the row on purpose: a route's own evenings differ enough that collapsing them would
present a single evening as the route's character — `78UP` appears twice below precisely because it
was good on two different days.

**Longest waits:**

| route | day | AWT | typical gap | bunched | gaps | headways |
|---|---|---|---|---|---|---|
| 433BUP | 12-14 | 46.2 min | 94.6 min | 15.7% | 0.0% | 115 |
| VASANT VIHAR METRO – CHHATARPUR METRO UP | 12-14 | 43.5 min | 11.8 min | 26.9% | 35.6% | 160 |
| 33AUP | 12-14 | 42.3 min | 36.1 min | 27.2% | 28.0% | 353 |
| 129DOWN | 12-14 | 41.9 min | 46.6 min | 24.4% | 16.0% | 156 |
| 794AUP | 12-14 | 41.5 min | 74.3 min | 36.3% | 0.0% | 201 |

**Shortest waits:**

| route | day | AWT | typical gap | bunched | headways |
|---|---|---|---|---|---|
| MC715UP | 12-14 | 5.4 min | 4.5 min | 14.6% | 1,281 |
| 78UP | 12-17 | 5.6 min | 4.4 min | 15.8% | 606 |
| 628STL-GHD-IDOWN | 12-14 | 6.2 min | 8.2 min | 13.8% | 790 |
| 78DOWN | 12-14 | 6.3 min | 3.7 min | 17.8% | 1,348 |
| 78UP | 12-14 | 6.4 min | 3.8 min | 16.4% | 1,296 |

Read together, the diagnosis differs by route:

- **433BUP** waits long because the service is *infrequent* — a 95-minute typical gap, almost no
  long gaps at all and nothing out of the ordinary in its bunching. Nothing is going wrong
  operationally; there are not enough buses.
- **VASANT VIHAR – CHHATARPUR UP** is the opposite, and the more damning case: a typical gap of
  **11.8 minutes** turned into a **43.5-minute** wait. The buses are there. 27% arrive bunched and
  36% of gaps are long. Frequency is adequate; reliability is not.

Those need different fixes, and one score hides which is which. That is why the report card
publishes `typical_headway_min`, `bunching_pct` and `gap_pct` next to the score.

## 6. Does any of this repeat? Partly — and only in the evening

Full analysis in **[repeatability.md](repeatability.md)**. This is the check that decides how much
weight anything above can carry: until 2026-12-17 no route had been observed twice in the same time
band.

Of 1,895 (route, band) cells thick enough to use, **707 were seen on more than one day** (37.3%),
and four night cells have now been seen on three. For those:

- The typical route's wait moves **33%** of itself between days. A route reported at 20 minutes
  might be 17–23 minutes on any given day.
- The **ranking** holds better than the minutes do. Spearman correlation of route wait between
  2026-12-14 and 2026-12-17:

| time band | routes compared | Spearman |
|---|---|---|
| Evening peak (16–21) | 406 | **0.492** |
| Night (21–04) | 301 | **0.247** |

The night comparison now rests on 301 routes rather than 133, and the correlation barely moved —
0.234 to 0.247. More than doubling the sample did not rescue it, which is the strongest evidence
yet that the night ranking is genuinely unstable rather than merely thin.

So the evening peak league table is reporting something real about routes — a route that waits
badly one evening tends to wait badly the next. **The night league table is not.** At ρ = 0.23 a
route's overnight position is mostly which night was recorded.

This lines up with section 2 and sharpens it: the night is both the **most uneven** band and the
**least reproducible** one. Those are consistent — service that is not run to a consistent pattern
will not produce a consistent ranking — but it means night figures should be read as "nights are
erratic", never as "this route is bad at night".

The eight least stable cells are six night and two evening peak; the eight most stable are six
evening peak and two night. That is a clear lean, not a clean split — and on 29 hours of feed it
*was* a clean split, eight out of eight each way. The exceptions appearing as soon as the night was
resampled is the same lesson as the 2.36× → 2.09× move above: the night's story is directionally
right and quantitatively unsettled.

## 7. Waits are now measured at named stops — and the arbitrary 500 m stand-in had been nearly right

Until the static feed arrived, waits were measured at reference points every 500 m along the route,
because the realtime feed carries no stops. The spacing was a guess: close enough to feel stop-like,
round enough to reason about.

Crossings are now measured at the real stops, placed on each route's official path by
`analytics/route_stops.py`. 1,852 of 1,861 routes switched over; the nine whose scheduled stop order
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

That comparison is frozen at the 29-hour rebuild on which both sides were measured. Re-running only
the right-hand column on more feed would compare two different things and prove nothing; the
current figures are in [headline.md](headline.md).

Eight metres apart on median spacing, and every headline figure inside its own rounding. The guess
landed within 1.6% of real stop spacing, so the published numbers had been measured at very nearly
stop granularity all along.

Worth being clear about what that is: luck as much as judgement. Nothing in the realtime feed could
have told us the right spacing, and 200 m or 1 km would have been just as defensible at the time and
considerably wrong.

**What the switch does buy is a name.** "The longest evening wait on route 729UP is at Air Force HQ
/ Subroto Park" is a sentence someone can act on; "at km 7.5" is not. 4,889 stops now carry enough
traffic to score.

Two things also improved on the way:

- **Ambiguous points fell from 2.05% to 1.13%, and to 0.98% on the current rebuild.** A real stop is less likely than an arbitrary point
  to sit where a route doubles back on itself — stops are placed where people wait, not in the
  middle of a flyover that passes under its own carriageway.
- The stops and the shapes are clearly from one survey: a stop sits a median **5 m** from its own
  route's line, not one of 64,966 lands more than 250 m away, and the scheduled stop order agrees
  with the geometry on **99.5%** of routes.

**Terminals are mostly missing, and that is the definition's doing.** A crossing is a bus passing a
point, which requires a fix on each side of it. A route's first stop usually sits at the very start
of its path, so there is no "before" to report from, and its last stop sits at the end. Measured
across all 1,851 routes:

| stop | share with any arrival measured |
|---|---|
| first stop of the route | **26.5%** |
| last stop of the route | **60.3%** |
| every stop in between | **97.2%** |

Nothing is going wrong; a terminal departure is simply not the same event as a pass-by, and this
method only sees pass-bys. But it matters for reading the report card, because a terminal is where
a journey starts, and the per-route stop chart therefore thins out at both ends for a reason that
has nothing to do with the service. Treating the first fix at or after a terminal as an arrival
would close the gap and is worth doing; it is a change to what a crossing *means*, so it is not
being made quietly as part of a figure refresh.

One further caution the stop-level view introduces. A route carries plenty of headways, but a single
stop in a single time band carries a median of **8** — 70 at most. Route-level figures are solid;
stop-level ones are indicative, and the app's per-stop chart should be read as a shape along the
route rather than as a measurement of any one stop.

## What these numbers are not

- **Not schedule adherence.** Everything is measured against each route's own observed behaviour.
  Excess wait time and on-time performance are still not computed: only 6.6% of observed trips
  start when the schedule says, and the nearest scheduled start is a median 5 minutes away, which
  is not a usable key. See [route_identity.md](route_identity.md).
- **Not typical.** 36.5 hours over three December days, recording broken whenever the laptop slept —
  it slept through the night of 17–18 December and cost about ten hours. Three days is the most any
  time band has been seen, and only the night has reached three. Weekly and seasonal effects are
  unmeasured.
- **Not ground-truthed.** Nobody has stood at a stop with a notebook. The buses sit a median
  **10.5 m** from their official route path, so the positions are sound and the line is right —
  but no crossing *time* has been checked against a bus a human saw arrive.
- **Not all of Delhi.** Cluster buses only. DTC's own fleet is promised to the feed but absent.
- **Biased toward routes that behave.** The repeatability check excludes thin cells, and thin,
  infrequent routes are the ones most likely to be unstable.
