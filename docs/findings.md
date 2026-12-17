# What the data says about Delhi's cluster buses

Rebuilt 2026-12-17 on the static feed's route identity. Every number below comes from
`mart_route_reliability`, `mart_point_wait` and `fct_headways`, over **18 hours of recorded
GTFS-RT** covering one evening peak, part of a midday, and two partial nights.

Routes are now named as they are printed on the bus — `764DOWN`, `433BUP` — because the static
feed names them. Earlier versions of this document labelled routes by arithmetic on the realtime
id, which merged unrelated routes; [route_identity.md](route_identity.md) explains what that cost
and why those older figures should not be quoted.

**Coverage:** 903 route directions scored, across 559 distinct bus numbers, from 466,387 measured
headways at 500 m reference points along 1,749 official route paths.

## 1. The wait is 1.9 times longer than the same buses, evenly spaced

Average Wait Time across all scored route directions is **19.3 minutes**, against a typical
headway of **20.3 minutes**.

If buses on a route ran at perfectly even spacing, a passenger arriving at random would wait half
the headway — 10.1 minutes. They wait **1.9×** that.

This is the central result, and it needs saying precisely: **none of that 1.9× is the timetable's
fault.** It is measured against each route's *own* observed typical gap, not against a schedule.
A route running every 20 minutes on average, perfectly evenly, would score 1.0. The excess is
unevenness alone — buses arriving in twos and threes with holes between them.

## 2. One gap in ten is under two minutes; nearly three in ten are over half an hour

Of 547,572 headways measured at reference points:

| gap between buses | share |
|---|---|
| under 2 minutes | 10.4% |
| median | 15.6 min |
| over 30 minutes | 29.2% |

Those two ends are the same phenomenon. A bus arriving 90 seconds behind another is not extra
service; it is a bus that should have been filling one of the 29.2% of gaps longer than half an
hour. One in ten buses arrives where a bus has just been.

## 3. Night service is the least even, and the evening peak is not much better

| time band | route directions | headways | AWT | typical gap | unevenness | bunched | gaps |
|---|---|---|---|---|---|---|---|
| midday | 115 | 15,808 | 6.3 min | 7.0 min | 1.79× | 13.0% | 19.7% |
| evening peak | 800 | 355,766 | 21.8 min | 23.0 min | 1.89× | 13.3% | 19.7% |
| night | 420 | 94,813 | 18.0 min | 18.7 min | 1.93× | 14.6% | 21.7% |

Unevenness is flat to slightly rising into the night: **1.79× midday, 1.89× evening peak, 1.93×
at night**. The intuition that congestion is what bunches buses does not survive this table — the
night, with empty roads, is the *least* even band of the three.

The midday row rests on 115 route directions and under 16,000 headways, a fraction of the evening
peak's. Treat its lower figure as thin, not as a finding. The early and morning-peak bands are
absent entirely: the recorder has not yet run through a morning.

## 4. A fifth of the places you can stand are worse than the average gap suggests

At **20.9%** of route reference points, the Average Wait Time exceeds the *mean* headway at that
same point — not half of it, the whole of it.

That is the arithmetic of bunching made concrete. More people are waiting during a long gap than
during a short one, so the long gaps dominate what is actually experienced. A timetable promising
"every 15 minutes" can deliver a 20-minute average wait at one stop in five without any bus
being late, because no bus was ever late — they were merely uneven.

## 5. The spread between routes is enormous

Evening peak, route directions with at least 100 measured headways.

**Longest waits:**

| route | AWT | typical gap | bunched | gaps | headways |
|---|---|---|---|---|---|
| 433BUP | 46.0 min | 93.9 min | 16.3% | 0.0% | 135 |
| REWARI BUS STAND – DHAULA KUAN-DOWN | 44.1 min | 51.4 min | 0.5% | 23.3% | 399 |
| VASANT VIHAR METRO – CHHATARPUR METRO UP | 43.8 min | 11.7 min | 26.1% | 35.9% | 184 |
| 33AUP | 42.4 min | 36.1 min | 27.3% | 29.4% | 374 |
| 129DOWN | 42.0 min | 45.9 min | 23.6% | 16.8% | 208 |
| 962ADOWN | 41.3 min | 83.5 min | 22.1% | 0.0% | 204 |

**Shortest waits:**

| route | AWT | typical gap | bunched | headways |
|---|---|---|---|---|
| MC715UP | 5.4 min | 4.4 min | 15.2% | 1,234 |
| 628STL-GHD-IDOWN | 6.1 min | 8.1 min | 15.6% | 946 |
| 78DOWN | 6.5 min | 3.7 min | 17.8% | 1,396 |
| 78UP | 6.7 min | 3.9 min | 15.8% | 1,307 |
| D-2303UP | 6.8 min | 5.5 min | 13.3% | 324 |

An eightfold spread, 5.4 to 46 minutes. But read the two tables together and the diagnosis
differs by route:

- **433BUP** and **962ADOWN** wait long because the service is *infrequent* — a 94-minute typical
  gap, and almost no bunching. Nothing is going wrong operationally; there simply are not enough
  buses.
- **VASANT VIHAR – CHHATARPUR UP** is the opposite, and the more damning case: a typical gap of
  **11.7 minutes** turned into a **43.8-minute** wait. The buses are there. 26% arrive bunched and
  36% of gaps are long. This is a route where frequency is adequate and reliability is not.

Those two failures need different fixes, and a single reliability score hides which is which.
That is why the report card publishes `typical_headway_min`, `bunching_pct` and `gap_pct`
alongside the score rather than only the score.

## 6. The buses really are where the feed says they are

The static feed ships the official route shapes, so the positions can be checked against
something that is not this project's own output. Observed fixes sit a median **10 metres** from
their route's official path, and 1,749 of 2,246 observed routes fit well enough to measure on.

That is the one external validation here, and it is worth stating plainly because everything above
depends on it: if the positions were wrong, the crossings would be wrong, and so would every
headway. They are not wrong. What remains uncertain is the *method*, not the *data*.

## What these numbers are not

- **Not schedule adherence.** Every figure is measured against each route's own observed behaviour.
  Excess wait time and on-time performance are still not computed: only 6.6% of observed trips
  start when the schedule says, and the nearest scheduled start is a median 5 minutes away, which
  is not a usable key. See the last section of [route_identity.md](route_identity.md).
- **Not typical.** 18 hours, one evening peak, no morning at all. Nothing here has been seen twice
  in the same time band, so no figure can yet be called a route's normal behaviour.
- **Not stop-level.** Waits are measured at points every 500 m along the route, not at stops. The
  static feed's 6,862 stops are loaded (`stg_stops`) but not yet used for arrivals.
- **Not ground-truthed.** Nobody has stood at a stop with a notebook. The 10 m figure above checks
  the positions against the official geometry; it does not check that a crossing time matches a
  bus a human saw arrive.
- **Not all of Delhi.** Cluster buses only. DTC's own fleet is promised to the feed but absent.
