"""Turning a route path plus its flagged reference points into map layers.

The headway marts drop reference points where the route's own path passes close to itself
(analytics/crossings.py). The app's route map drew the whole path in one colour, so a reader
could not tell which stretches the numbers actually cover. These helpers cut the path into the
stretches those points stand for.

Distances are metres along the path in EPSG:32643, the same projection crossings.py measures
`ref_point_m` in, so a reference point lands in the same place here as it did there.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterable, Sequence

import numpy as np
import shapely
from pyproj import Transformer
from shapely import LineString

TO_M = Transformer.from_crs("EPSG:4326", "EPSG:32643", always_xy=True)
TO_WGS84 = Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True)

SPACING_M = 500.0
# How finely a flagged stretch is redrawn. Fine enough that it hugs the path it covers, coarse
# enough that a 60 km route stays a few hundred points.
STEP_M = 50.0


def project(line: LineString) -> LineString:
    """Lon/lat line to metres."""
    xy = np.asarray(line.coords)
    x, y = TO_M.transform(xy[:, 0], xy[:, 1])
    return LineString(np.column_stack([x, y]))


def flagged_spans(
    ref_points_m: Iterable[float],
    length_m: float,
    spacing: float = SPACING_M,
    all_points_m: Iterable[float] | None = None,
) -> list[tuple[float, float]]:
    """Merge each flagged point's neighbourhood into non-overlapping spans.

    A reference point stands for the stretch nearer to it than to its neighbours. Give
    `all_points_m` -- every reference point on the route, flagged or not -- and each span runs to
    the midpoint between the point and each neighbour, which is what that sentence actually means.
    Without it each point falls back to half a `spacing` either side, which was exact when points
    were evenly spaced and is an approximation now that they are real stops: stops cluster in the
    centre of town and thin out towards the terminals.

    Neighbouring flagged points join up, which is the common case: a route doubles back over a
    kilometre, not over one stop.
    """
    half = spacing / 2.0
    neighbours = sorted(float(p) for p in all_points_m) if all_points_m is not None else None
    spans: list[list[float]] = []
    for point in sorted(float(p) for p in ref_points_m):
        if neighbours:
            lo_bound, hi_bound = _midpoints(point, neighbours, half)
        else:
            lo_bound, hi_bound = point - half, point + half
        lo = max(0.0, lo_bound)
        hi = min(length_m, hi_bound)
        if hi <= lo:
            continue
        if spans and lo <= spans[-1][1] + 1e-6:
            spans[-1][1] = max(spans[-1][1], hi)
        else:
            spans.append([lo, hi])
    return [(lo, hi) for lo, hi in spans]


def _midpoints(point: float, neighbours: list[float], half: float) -> tuple[float, float]:
    """Half way to the previous reference point and half way to the next.

    At either end of the route there is no neighbour on that side, so the fallback half-spacing
    is used there rather than running the span to the terminus.
    """
    i = bisect_left(neighbours, point)
    before = neighbours[i - 1] if i > 0 else None
    after = neighbours[i + 1] if i + 1 < len(neighbours) else None
    lo = (point + before) / 2.0 if before is not None else point - half
    hi = (point + after) / 2.0 if after is not None else point + half
    return lo, hi


def span_paths(
    line: LineString,
    ref_points_m: Iterable[float],
    spacing: float = SPACING_M,
    step_m: float = STEP_M,
    all_points_m: Iterable[float] | None = None,
) -> list[list[Sequence[float]]]:
    """Lon/lat coordinate lists for the flagged stretches, ready for a pydeck PathLayer.

    `line` is the stored WGS84 path. Returns one list of [lon, lat] pairs per stretch; empty
    when nothing is flagged, which is the majority of routes.
    """
    metric = project(line)
    out: list[list[Sequence[float]]] = []
    for lo, hi in flagged_spans(ref_points_m, metric.length, spacing, all_points_m):
        along = np.append(np.arange(lo, hi, step_m), hi)
        xy = shapely.get_coordinates(shapely.line_interpolate_point(metric, along))
        lon, lat = TO_WGS84.transform(xy[:, 0], xy[:, 1])
        out.append([[float(a), float(b)] for a, b in zip(lon, lat, strict=True)])
    return out


def flagged_share(spans: Iterable[tuple[float, float]], length_m: float) -> float:
    """Percentage of the route's length covered by flagged stretches."""
    if length_m <= 0:
        return 0.0
    covered = sum(hi - lo for lo, hi in spans)
    return 100.0 * min(covered, length_m) / length_m
