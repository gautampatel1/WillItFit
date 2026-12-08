"""Stairs (innovation 3): side-view stair scenes for the 2D planner, a building-code
stair prior, and a StairFlight path segment.

Geometry (side view, x along the stair, y up, cm). n risers of height r, n-1 treads of
run t, nosing line y = r + x r / t. Two ceiling types:
  * "open":     the lower ceiling (height ceiling_bottom) ends at a bulkhead where the
                vertical headroom above the nosing line equals `headroom`; beyond it the
                stairwell is open up to the upper ceiling.
  * "enclosed": a sloped soffit runs parallel to the nosing line at `headroom`, meeting
                the flat lower and upper ceilings (narrow walk-up stairwells).
Across the stair, the object's third dimension must fit `clear_width` (between handrails).
Landings at both ends are long enough to place the object fully off the stairs.

Stair prior: step-by-step readings from a reconstruction are noisy, but building codes
require near-identical steps (US IRC R311.7.5: risers within 3/8 in of each other), so
the floor-to-floor rise divided by the riser count is a second, often better, estimate.
The two are combined by inverse variance, and values outside code ranges are flagged
(older homes may legitimately violate code; they are flagged, not forced).
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import permutations
from typing import Optional, Sequence, Union

import numpy as np

from .geometry import Measurement, _value
from .planner2d import passable, rect

IN = 2.54
CODE = {  # US IRC R311.7 (residential), cm
    "riser_max": 7.75 * IN, "tread_min": 10 * IN, "riser_tolerance": 0.375 * IN,
    "headroom_min": 80 * IN, "width_min": 36 * IN, "handrail_projection_max": 4.5 * IN,
}


@dataclass
class StairScene:
    n_risers: int
    riser: float
    tread: float
    headroom: float
    ceiling_bottom: float = 244.0
    ceiling_top: float = 244.0
    kind: str = "open"
    landing: float = 260.0

    def polygons(self):
        n, r, t, h = self.n_risers, self.riser, self.tread, self.headroom
        run = (n - 1) * t
        x_end = run + self.landing
        top_floor, top_ceil = n * r, n * r + self.ceiling_top
        floor = [(-self.landing, 0.0), (0.0, 0.0)]
        for i in range(n - 1):
            floor += [(i * t, (i + 1) * r), ((i + 1) * t, (i + 1) * r)]
        floor += [(run, top_floor), (x_end, top_floor)]
        x_bot = (self.ceiling_bottom - h - r) * t / r  # where nosing-line headroom = h
        if self.kind == "open":
            ceil = [(x_end, top_ceil), (x_bot, top_ceil), (x_bot, self.ceiling_bottom),
                    (-self.landing, self.ceiling_bottom)]
        elif self.kind == "enclosed":
            x_top = (top_ceil - h - r) * t / r
            ceil = [(x_end, top_ceil), (min(x_top, x_end), top_ceil), (x_bot, self.ceiling_bottom),
                    (-self.landing, self.ceiling_bottom)]
        else:
            raise ValueError("kind must be 'open' or 'enclosed'")
        free = np.array(floor + ceil, float)
        start = rect(-self.landing, 0, -0.45 * self.landing, self.ceiling_bottom)
        goal = rect(run + 0.55 * self.landing, top_floor, x_end, top_ceil)
        return free, start, goal


def side_candidates(obj, values: dict, clear_width: float, inflate: float = 0.0):
    """(side length, side thickness) rectangles to test, given what fits across the stair."""
    cands = set()
    if hasattr(obj, "extents"):  # profile: carried lengthwise, rolled to fit the width
        w, v = obj.extents(values, inflate)
        ok = w[0] <= clear_width
        L = float(_value(obj.length, values)) + inflate
        if ok.any():
            cands.add((L, float(v[0][ok].min())))
    dims = [float(d) for d in obj.dims(values, inflate)]
    for across, a, b in permutations(dims, 3):
        if across <= clear_width:
            cands.add((max(a, b), min(a, b)))
    return sorted(cands, key=lambda c: (c[1], c[0]))  # thinnest first: most likely to pass


def stair_passable(scene: StairScene, obj, values: Optional[dict] = None, clear_width: float = 80.0,
                   inflate: float = 0.0, res: float = 1.0, n_theta: int = 180) -> bool:
    values = values or {}
    free, start, goal = scene.polygons()
    for L, b in side_candidates(obj, values, clear_width, inflate):
        if passable(free, rect(-L / 2, -b / 2, L / 2, b / 2), start, goal,
                    res=res, n_theta=n_theta).passable:
            return True
    return False


# ------------------------------------------------------------------ stair prior


def combine(estimates: Sequence[tuple]) -> tuple:
    """Inverse-variance combination of (mean, sd) pairs; sd 0 entries dominate."""
    est = [(m, s) for m, s in estimates if m is not None]
    exact = [m for m, s in est if s <= 0]
    if exact:
        return float(np.mean(exact)), 0.0
    w = np.array([1 / s ** 2 for _, s in est])
    mu = float(np.sum(w * np.array([m for m, _ in est])) / w.sum())
    return mu, float(np.sqrt(1 / w.sum()))


def estimate_stair(n_risers: int, riser_readings: Sequence[float] = (), reading_sd: float = 1.0,
                   total_rise: Optional[float] = None, total_rise_sd: float = 1.0,
                   tread_readings: Sequence[float] = (), total_run: Optional[float] = None,
                   total_run_sd: float = 1.0) -> dict:
    """Riser and tread estimates with uncertainty, using code uniformity as a prior."""
    out, flags = {}, []
    for name, readings, total, total_sd, count in (
            ("riser", riser_readings, total_rise, total_rise_sd, n_risers),
            ("tread", tread_readings, total_run, total_run_sd, n_risers - 1)):
        parts = []
        if len(readings):
            rd = np.asarray(readings, float)
            spread = float(np.std(rd, ddof=1)) if len(rd) > 1 else reading_sd
            # Code says steps are near-identical, so the spread is mostly measurement noise.
            parts.append((float(rd.mean()), max(spread, reading_sd) / np.sqrt(len(rd))))
            if rd.max() - rd.min() > CODE["riser_tolerance"] + 3 * reading_sd:
                flags.append(f"{name} readings vary more than code allows: check for a non-uniform step")
        if total is not None and count > 0:
            parts.append((total / count, total_sd / count))
        if not parts:
            raise ValueError(f"No readings for {name}")
        out[name] = combine(parts)
    if out["riser"][0] > CODE["riser_max"]:
        flags.append("riser above the code maximum (older stair or measurement error)")
    if out["tread"][0] < CODE["tread_min"]:
        flags.append("tread below the code minimum (older stair or measurement error)")
    out["flags"] = flags
    return out


# ------------------------------------------------------------- path segment


@dataclass
class StairFlight:
    """A straight stair flight as a Path segment.

    Slow (one planner run per candidate orientation), so probability_of_fit should be
    run with a small n (the runner uses 40 samples when a path contains stairs).
    """

    n_risers: int
    riser: Union[Measurement, float]
    tread: Union[Measurement, float]
    headroom: Union[Measurement, float]
    clear_width: Union[Measurement, float]
    ceiling_bottom: Union[Measurement, float] = 244.0
    ceiling_top: Union[Measurement, float] = 244.0
    kind: str = "open"
    res: float = 2.0
    n_theta: int = 120
    name: str = "stairs"
    slow: bool = True

    def _scene(self, vals):
        return StairScene(self.n_risers, vals["riser"], vals["tread"], vals["headroom"],
                          vals["ceiling_bottom"], vals["ceiling_top"], self.kind)

    def fits(self, obj, values, inflate=0.0):
        fields = ("riser", "tread", "headroom", "clear_width", "ceiling_bottom", "ceiling_top")
        arrs = {f: np.atleast_1d(_value(getattr(self, f), values)) for f in fields}
        n = max(len(a) for a in arrs.values())
        obj_vals = {k: np.atleast_1d(v) for k, v in values.items()}
        out = np.zeros(n, bool)
        cache = {}
        for i in range(n):
            vals = {f: float(a[i % len(a)]) for f, a in arrs.items()}
            ov = {k: float(v[i % len(v)]) for k, v in obj_vals.items()}
            key = tuple(round(2 * v) / 2 for v in list(vals.values()) + list(ov.values()))
            if key not in cache:
                cache[key] = stair_passable(self._scene(vals), obj, ov, vals["clear_width"],
                                            inflate=float(np.mean(inflate)), res=self.res,
                                            n_theta=self.n_theta)
            out[i] = cache[key]
        return out if n > 1 else out[0]

    def measurements(self):
        return [m for m in (self.riser, self.tread, self.headroom, self.clear_width,
                            self.ceiling_bottom, self.ceiling_top) if isinstance(m, Measurement)]
