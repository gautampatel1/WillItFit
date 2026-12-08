"""Geometry engine v0: can a rigid box pass a doorway or a right-angle hallway turn?

All lengths are in centimetres. Every check is vectorised: any measurement may be a
NumPy array of samples, so the same code gives a deterministic verdict (scalars) or a
Monte Carlo distribution (arrays) for the uncertainty layer.

Scope of v0 (stated so nobody over-reads the results):
  * Objects are rigid boxes (length x width x height). Profiles (an L-shaped sofa),
    deformable items and detachable legs come later (innovation 5).
  * Doorway: the object travels straight through the opening and may be rotated in
    the plane of the opening (Carver's rectangle-in-rectangle condition).
  * Hallway turn: plan-view motion around a right-angle corner between two arms of
    given widths (the "moving a sofa around a corner" problem for a rectangle),
    with the object's vertical dimension checked against the clear height.
  * The object may be stood on any face (all three choices of vertical axis).
  * Stairs and landings are not modelled yet (innovation 3, next milestone).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Sequence, Union

import numpy as np

ArrayLike = Union[float, np.ndarray]

# Angle grids used to minimise the corner-length function: a coarse pass over
# (0, pi/2), then a fine pass of +/- one coarse step around each sample's minimum.
# Effective resolution is about 0.0002 rad, far below a millimetre in length.
_COARSE = np.linspace(1e-3, np.pi / 2 - 1e-3, 241)
_STEP = _COARSE[1] - _COARSE[0]
_FINE = np.linspace(-_STEP, _STEP, 33)


def _corner_L(a, c, b, theta):
    s, co = np.sin(theta), np.cos(theta)
    return a / s + c / co - b / (s * co)


@dataclass(frozen=True)
class Measurement:
    """A measured length with its 1-sigma uncertainty, both in cm."""

    mean: float
    sd: float = 0.0
    name: str = ""

    def sample(self, n: int, rng: np.random.Generator) -> np.ndarray:
        if self.sd <= 0:
            return np.full(n, float(self.mean))
        return np.clip(rng.normal(self.mean, self.sd, n), 0.0, None)


def _value(x: Union[Measurement, float], values: Dict[str, ArrayLike]) -> ArrayLike:
    """Resolve a Measurement to its sampled or nominal value."""
    if isinstance(x, Measurement):
        return values.get(x.name, x.mean)
    return float(x)


# --------------------------------------------------------------------------- object


@dataclass
class Box:
    """A rigid box-shaped object (cardboard proxy or real item), dimensions in cm."""

    length: Union[Measurement, float]
    width: Union[Measurement, float]
    height: Union[Measurement, float]
    name: str = "object"

    def dims(self, values: Dict[str, ArrayLike], inflate: ArrayLike = 0.0):
        """Return (l, w, h) with every dimension grown by `inflate` cm.

        `inflate` models hand clearance for carriers, or is used by the margin search.
        """
        return tuple(_value(d, values) + inflate for d in (self.length, self.width, self.height))


# ------------------------------------------------------------------ pure geometry


def rect_fits_in_rect(p: ArrayLike, q: ArrayLike, A: ArrayLike, B: ArrayLike) -> np.ndarray:
    """Can a p x q rectangle fit inside an A x B rectangle, rotation allowed?

    Uses Carver's condition (1956). Inputs broadcast; order of sides does not matter.
    """
    p, q, A, B = np.broadcast_arrays(*(np.asarray(v, dtype=float) for v in (p, q, A, B)))
    big, small = np.maximum(p, q), np.minimum(p, q)
    Big, Small = np.maximum(A, B), np.minimum(A, B)

    axis_aligned = (big <= Big) & (small <= Small)

    with np.errstate(divide="ignore", invalid="ignore"):
        carver = ((Big + Small) / (big + small)) ** 2 + ((Big - Small) / (big - small)) ** 2 >= 2.0
    rotated = (big > Big) & (small <= Small) & (big != small) & carver
    return axis_aligned | rotated


def corner_max_length(a: ArrayLike, c: ArrayLike, b: ArrayLike) -> np.ndarray:
    """Longest rectangle of thickness b that can turn a right-angle corner.

    a, c: widths of the incoming and outgoing arms. For angle theta of the object's
    long axis, the longest object that fits with its outer edge against both outer
    walls and its inner edge clearing the inner corner is

        L(theta) = a / sin(theta) + c / cos(theta) - b / (sin(theta) cos(theta)).

    The object can make the turn iff its length <= min over theta of L(theta), and
    b < min(a, c). Returns -inf where b is too thick for either arm.
    """
    a, c, b = np.broadcast_arrays(*(np.asarray(v, dtype=float) for v in (a, c, b)))
    fa, fc, fb = (v.reshape(-1, 1) for v in (a, c, b))
    coarse = _corner_L(fa, fc, fb, _COARSE[None, :])
    best = _COARSE[np.argmin(coarse, axis=1)][:, None]
    fine_theta = np.clip(best + _FINE[None, :], 1e-4, np.pi / 2 - 1e-4)
    fine = _corner_L(fa, fc, fb, fine_theta).min(axis=1)
    out = np.minimum(fine, coarse.min(axis=1)).reshape(a.shape)
    return np.where(b < np.minimum(a, c), out, -np.inf)


# ---------------------------------------------------------------- path segments


@dataclass
class Doorway:
    """A doorway the object goes straight through.

    Clear width = frame width - 2 x stop depth - slab thickness (if the door is left on
    its hinges and opened 90 degrees, the slab eats into the opening). Removing the door
    recovers the slab thickness: this is the lightweight version of innovation 6.
    """

    frame_width: Union[Measurement, float]
    frame_height: Union[Measurement, float]
    slab_thickness: Union[Measurement, float] = 4.4  # typical 1 3/4 in interior door
    stop_depth: Union[Measurement, float] = 1.3  # typical door-stop moulding per side
    door_removed: bool = False
    name: str = "doorway"

    def clear_size(self, values):
        w = _value(self.frame_width, values) - 2 * _value(self.stop_depth, values)
        if not self.door_removed:
            w = w - _value(self.slab_thickness, values)
        return w, _value(self.frame_height, values)

    def fits(self, obj: Box, values, inflate=0.0) -> np.ndarray:
        W, H = self.clear_size(values)
        if hasattr(obj, "doorway_ok"):  # profile-aware objects (willitfit.profile)
            return np.asarray(obj.doorway_ok(W, H, values, inflate))
        l, w, h = obj.dims(values, inflate)
        ok = False
        # Travel along each axis in turn; the other two dims form the cross-section.
        for p, q in ((w, h), (l, h), (l, w)):
            ok = ok | rect_fits_in_rect(p, q, W, H)
        return np.asarray(ok)

    def measurements(self) -> List[Measurement]:
        return [m for m in (self.frame_width, self.frame_height, self.slab_thickness,
                            self.stop_depth) if isinstance(m, Measurement)]


@dataclass
class HallwayTurn:
    """A right-angle turn between two arms (hallway-to-hallway or hallway-to-door).

    arm_in / arm_out: clear widths of the two arms. clear_height: the lowest overhead
    limit in the turn (ceiling, door head or soffit). For a door off a hallway, pass
    the door's clear width as arm_out. By default the door is treated as a long arm
    (closed form, fast, conservative). With into_room=True the 2D planner solves the real
    plan view with a room behind the door (willitfit.doorturn), which allows rotating
    past the jamb and hooking a sofa profile; it is slower, so the runner uses fewer
    Monte Carlo samples for such paths.
    """

    arm_in: Union[Measurement, float]
    arm_out: Union[Measurement, float]
    clear_height: Union[Measurement, float]
    name: str = "turn"
    into_room: bool = False
    jamb_depth: float = 11.5

    @property
    def slow(self) -> bool:
        return self.into_room

    def _closed_form(self, obj, a, c, H, values, inflate):
        if hasattr(obj, "turn_ok"):  # profile-aware objects (willitfit.profile)
            return np.asarray(obj.turn_ok(a, c, H, values, inflate))
        l, w, h = obj.dims(values, inflate)
        ok = False
        # Choose which dimension stands vertical; the other two form the footprint.
        for vert, f1, f2 in ((h, l, w), (w, l, h), (l, w, h)):
            L, b = np.maximum(f1, f2), np.minimum(f1, f2)
            ok = ok | ((vert <= H) & (L <= corner_max_length(a, c, b)))
        return np.asarray(ok)

    def fits(self, obj: Box, values, inflate=0.0) -> np.ndarray:
        a, c = _value(self.arm_in, values), _value(self.arm_out, values)
        H = _value(self.clear_height, values)
        ok = self._closed_form(obj, a, c, H, values, inflate)
        if not self.into_room or bool(np.all(ok)):
            return ok
        from .doorturn import door_turn_ok

        arrs = [np.atleast_1d(x) for x in (a, c, H)]
        vals = {k: np.atleast_1d(v) for k, v in values.items()}
        n = max([len(x) for x in arrs] + [len(v) for v in vals.values()] + [1])
        out = np.broadcast_to(ok, (n,)).copy()
        cache = {}
        for i in np.nonzero(~out)[0]:
            ai, ci, Hi = (float(x[i % len(x)]) for x in arrs)
            vi = {k: float(v[i % len(v)]) for k, v in vals.items()}
            key = tuple(round(2 * x) / 2 for x in [ai, ci, Hi] + list(vi.values()))
            if key not in cache:
                cache[key] = door_turn_ok(obj, vi, ai, ci, Hi, float(np.mean(inflate)), self.jamb_depth)
            out[i] = cache[key]
        return out if n > 1 else out[0]

    def measurements(self) -> List[Measurement]:
        return [m for m in (self.arm_in, self.arm_out, self.clear_height)
                if isinstance(m, Measurement)]


Segment = Union[Doorway, HallwayTurn]


@dataclass
class Path:
    """An ordered delivery path. The object may be re-oriented between segments
    (there is room to do so in the spaces between pinch points)."""

    segments: Sequence[Segment]
    name: str = "path"

    def fits(self, obj: Box, values=None, inflate=0.0) -> np.ndarray:
        values = values or {}
        ok = True
        for seg in self.segments:
            ok = ok & seg.fits(obj, values, inflate)
        return np.asarray(ok)

    def segment_fits(self, obj: Box, values=None, inflate=0.0):
        values = values or {}
        return {seg.name: np.asarray(seg.fits(obj, values, inflate)) for seg in self.segments}

    def measurements(self, obj: Box) -> List[Measurement]:
        ms = [m for seg in self.segments for m in seg.measurements()]
        ms += [d for d in (obj.length, obj.width, obj.height) if isinstance(d, Measurement)]
        # The same physical measurement may feed several segments (a hallway section is the
        # out-arm of one turn and the in-arm of the next): keep one copy so it is sampled once.
        uniq = {}
        for m in ms:
            if not m.name:
                raise ValueError("Every Measurement needs a non-empty name.")
            if m.name in uniq and (uniq[m.name].mean, uniq[m.name].sd) != (m.mean, m.sd):
                raise ValueError(f"Measurement name '{m.name}' is used for two different values.")
            uniq[m.name] = m
        return list(uniq.values())
