# 004. Average Wait Time, not Excess Wait Time

**Status:** accepted · 2026-12-16, replacing the original plan

## Context

The plan called for **Excess Wait Time**, the metric Transport for London uses for high-frequency
routes: `EWT = AWT − SWT`, the wait above what the timetable implies.

Profiling the feed showed there is no timetable to subtract. Every trip is
`schedule_relationship = ADDED`, and `start_time` is written as the bus starts moving — a median of
13 seconds before its first sighting, with 72.6% inside a minute. See
[../data_profile.md](../data_profile.md).

## Decision

Report **Average Wait Time**, `AWT = Σh² / (2 Σh)`, and compare it with the floor that the *same
buses evenly spaced* would give, `mean(h) / 2`. The ratio is at least 1 by construction and reaches
1 only when every gap is identical, so it measures unevenness with nothing assumed.

Bunching and long gaps are measured against **each route's own median headway** for that hour, and
every surface — models, app, docs — says so rather than implying a timetable.

## Consequences

- The headline number, 1.66× the even-service wait, needs no external data and cannot be argued
  down by disputing a timetable.
- On-time performance and "ghost trips" are simply not reported. They are listed as blocked on
  static GTFS rather than approximated.
- "Bunched" here means uneven *for this route*, which is a weaker claim than "off timetable". A route
  that is reliably bad looks consistent.
- When static GTFS arrives, SWT drops in beside AWT and EWT becomes a subtraction. Nothing already
  built has to be undone.
