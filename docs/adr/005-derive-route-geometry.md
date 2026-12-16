# 005. Derive route paths from GPS, and use reference points instead of stops

**Status:** accepted · 2026-12-16

## Context

Linear referencing — the step that turns positions into "this bus passed here at this time" — needs
two things the static GTFS would normally provide: a polyline per route (`shapes.txt`) and stop
positions along it (`stops.txt`, `stop_times.txt`). The realtime feed has neither, the portal serves
static GTFS only through a browser, and the public archives are dead (dataspace.mobi returns 404,
Transitland sits behind Cloudflare).

Waiting for the static feed would have blocked the entire product.

## Decision

Derive both from the buses.

- **Path:** per route direction, take the **p80-length** trip as the reference and simplify it at
  25 m. Not the longest: some trip ids are never closed and wander off to a depot. Score the fit as
  the median distance from other trips' fixes to the line, **measured only inside the reference's
  extent**, since a trip running past either end is longer rather than wrong. Mark a route `low` and
  exclude it when its trips disagree.
- **Stops:** reference points every 500 m along the path, in place of stops.

## Consequences

- 980 of 1,226 route directions came out clean: median fix-to-path distance 10.9 m, 97% of fixes
  within 150 m, about 21,000 km of geometry. 246 are excluded rather than guessed at.
- Holding fixes out puts the interpolation's median error at 2.4 s, with 96.6% within 30 s
  ([../validation.md](../validation.md)).
- A point is not a stop. Waits are "along the route", not "at Kashmere Gate", which is weaker for a
  reader and fine for comparing routes.
- The 1.4% error tail is where a path passes close to itself and projection is ambiguous. Flagging
  self-proximate points is known, and not done.
- Swapping in real stops later is a change of input, not of method: stops project onto the same
  lines and everything downstream is unchanged.
