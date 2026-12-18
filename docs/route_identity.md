# Which bus route is this? The static feed's answer, and what the guess cost

Written 2026-12-17, the morning the static GTFS feed arrived. Figures refreshed 2026-12-18 against 36.5 hours of feed.

## The problem

The realtime feed sends a bare numeric `route_id` and nothing else — no name, no direction, no
shape. But reliability is measured *per route direction*: a headway is the gap between one bus and
the next **going the same way on the same road**. So the project needed to know which realtime ids
were the two directions of one route, and the feed does not say.

The inference was arithmetic. Route ids appeared to come in pairs, so:

```sql
route_pair = CAST((route_id + 1) / 2 AS INT)   -- the physical route
direction  = route_id % 2                      -- which way along it
```

This was documented as an assumption from the start. It was never testable, because there was
nothing to test it against.

## What the static feed says

`routes.txt` carries `route_short_name`: the bus number with `UP` or `DOWN` appended.

```
agency_id,route_id,route_long_name,route_short_name,...
DIMTS,1,102ADOWN,102ADOWN,Rohini Sec 22 Terminal to Azadpur Terminal
DIMTS,4,102AUP,102AUP,Azadpur Terminal to Rohini Sec 22 Terminal
```

So the identity was there all along, one join away. The number is the route, the suffix is the
direction, and the realtime `route_id` joins straight to it — 97.79% of observed fixes are on a
route the static feed names, and 2,386 of the 2,600 observed route ids are named.

## The guess was wrong, and here is how wrong

102A's two directions are ids **1 and 4**, not 1 and 2. Ids are not contiguous, so the arithmetic
does not land on pairs.

Worse, `CAST((route_id + 1) / 2 AS INT)` **rounds** in DuckDB rather than truncating, so ids 6, 7
and 8 all map to pair 4. Of the 2,103 `(route_pair, direction)` groups the expression produces:

| | groups |
|---|---|
| hold more than one route id | 471 |
| **mix genuinely different routes** | **470** |
| mix an UP working with a DOWN one | 115 |

Examples, each a single group the pipeline treated as one route direction:

```
102LSTLDOWN  +  102STLDOWN          two different workings of route 102
119LSTL-BD-1UP  +  120AUP           two different routes entirely
123UP  +  125A-EXTUP
```

## What it cost

The static feed also ships `shapes.txt`, so the derived route paths can now be checked against the
official ones. Reproduce all of this with `python -m analytics.compare_geometry`; the generated
table is [geometry_comparison.md](geometry_comparison.md). For the 751 routes both methods rate as
good:

- The derived path sits a median **12.6 m** from the official one. **84.7%** are within 50 m.
- So the derivation itself worked. The reference-trajectory method was sound.
- But **10.1%** are out by more than 150 m, some by kilometres (worst: 35.6 km), with derived
  lengths up to 20× the official one.

Splitting those by whether the group was glued together settles the cause:

| group | routes | median separation | off by over 150 m |
|---|---|---|---|
| one real route | 603 | 12.1 m | **3.8%** |
| two or more glued | 148 | 18.9 m | **35.8%** |

A ninefold difference, and **70% of all badly wrong paths** come from glued groups, which are only
20% of the routes compared. The method was fine; the grouping was the flaw. A route built from two
routes' trajectories is a line through both, which is a line through neither.

## What changed

The analysis unit is now the static feed's `route_id` — already one direction of one named
working — with `route_key` (the shared bus number) and `direction_id` carried for labelling. The
derived `route_pair` is gone from the pipeline. Routes are labelled by name read from the feed,
not computed: `764DOWN`, not `route 1528`.

Route paths now come from `shapes.txt` (`analytics/route_shapes.py`) rather than from the buses.
Two consequences beyond correctness:

- Reference points where a path passes close to itself fell from **6.54% to 2.03%**. Much of that
  flagging was the derived paths doubling back through two different routes, not real loops.
- Observed positions sit a median **10.5 m** from the official path, with 1,861 of 2,388 observed
  routes fitting well. That is the first number in this project validated against something other
  than its own output.

`analytics/route_geometry.py` is kept: it still covers the 201 observed routes the static feed
does not name, and it is the only way to check the official shapes back.

## What the static feed still does not give us

Schedule adherence. The realtime `trip_id` is `route_HH_MM_serial` and looks like it should match
a scheduled trip, but it does not:

- Only **6.6%** of observed trips start at a time the schedule lists for that route.
- The nearest scheduled start is a median **5 minutes** away; 55% are within 5 min, 76% within 15.

With a median 21 scheduled trips per route per day, "within 5 minutes" is signal rather than
coincidence, but it is not a key. Assigning observed trips to scheduled ones on nearest start time
would be a guess of the same kind this document is about, so **excess wait time and on-time
performance are still not computed.** Headways and wait time stay observed-only, which is what the
feed can actually support.
