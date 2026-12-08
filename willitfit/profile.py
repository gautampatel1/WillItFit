"""Profile-aware sofa model: a sofa is its side profile (L-shape) extruded along its length.

Why boxes are wrong for sofas: a 99 cm-deep sofa goes through a 79 cm door because movers
carry it lengthwise and roll it so the profile's narrowest direction spans the door. The
retailer's "diagonal depth" is that narrowest width. A box of the same depth never fits.

Side profile (x = depth from the front, y = height), counter-clockwise:
    (0, 0) -> (D, 0) -> (D, H) -> (D - back_top, H) -> (D - back_base, arm_h) -> (0, arm_h)
i.e. a base block up to arm height plus a back that tapers from back_base (thickness at
arm height) to back_top (thickness at the top). D and H may carry uncertainty.

`from_listing` calibrates back_top so that the profile's minimum width equals the
published diagonal depth: this is the "profile-aware object model from a listing" item in
the proposal (Sec. 10, dependent claims).

The class plugs into Doorway and HallwayTurn (geometry.py) through `doorway_ok` and
`turn_ok`, so P(fit), margins and the runner work unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Union

import numpy as np

from .geometry import Measurement, _value, corner_max_length, rect_fits_in_rect

_PHI = np.linspace(0, np.pi, 361)[:-1]  # roll angles; extents are pi-periodic
_C, _S = np.cos(_PHI), np.sin(_PHI)


@dataclass
class ProfileBox:
    length: Union[Measurement, float]
    width: Union[Measurement, float]  # overall depth D
    height: Union[Measurement, float]  # overall height H
    arm_height: float
    back_base: float
    back_top: float
    name: str = "sofa"
    # Narrowest door (cm, 11.5 cm jamb) the profile can be HOOKED through when the sofa is
    # stood on end, found with the 2D planner (benchmark/compute_hook_widths.py). Rotating
    # while translating lets a non-convex L pass a gap narrower than its diagonal depth.
    hook_min_width: float | None = None

    # ---- shape
    def vertices(self, values, inflate=0.0):
        D = np.atleast_1d(_value(self.width, values) + inflate).astype(float)
        H = np.atleast_1d(_value(self.height, values) + inflate).astype(float)
        D, H = np.broadcast_arrays(D, H)
        ah = np.full_like(D, self.arm_height + inflate / 2)
        z = np.zeros_like(D)
        xs = np.stack([z, D, D, D - self.back_top, D - self.back_base, z], -1)
        ys = np.stack([z, z, H, H, ah, ah], -1)
        return xs, ys  # (N, 6) each

    def extents(self, values, inflate=0.0):
        """Horizontal and vertical extent of the profile at every roll angle: (N, M)."""
        xs, ys = self.vertices(values, inflate)
        px = xs[..., None] * _C - ys[..., None] * _S
        py = xs[..., None] * _S + ys[..., None] * _C
        return px.max(1) - px.min(1), py.max(1) - py.min(1)

    def min_width(self, values=None):
        w, _ = self.extents(values or {})
        return float(w.min())

    def dims(self, values, inflate=0.0):
        return tuple(_value(d, values) + inflate for d in (self.length, self.width, self.height))

    # ---- passability hooks used by geometry.py
    def doorway_ok(self, W, Hd, values, inflate=0.0):
        l, d, h = self.dims(values, inflate)
        # Lengthwise through the door: some roll angle fits the profile in W x Hd.
        w, v = self.extents(values, inflate)
        W_, Hd_ = np.atleast_1d(W)[:, None], np.atleast_1d(Hd)[:, None]
        lengthwise = np.any((w <= W_) & (v <= Hd_), axis=1)
        # Other travel directions: cross-section is a length x (depth or height) rectangle.
        other = rect_fits_in_rect(l, d, W, Hd) | rect_fits_in_rect(l, h, W, Hd)
        ok = lengthwise | other
        if self.hook_min_width is not None:  # stood on end and hooked through
            ok = ok | ((np.atleast_1d(l) <= np.atleast_1d(Hd)) &
                       (np.atleast_1d(W) >= self.hook_min_width + inflate))
        return np.squeeze(ok)

    def turn_ok(self, a, c, Hc, values, inflate=0.0):
        l, d, h = self.dims(values, inflate)
        w, v = self.extents(values, inflate)
        Hc_ = np.atleast_1d(Hc)[:, None]
        # Carried horizontally and rolled: thinnest plan-view width with headroom respected.
        b_roll = np.where(v <= Hc_, w, np.inf).min(axis=1)
        flat = np.atleast_1d(l) <= corner_max_length(a, c, b_roll)
        # Stood on end (length vertical): footprint is the profile; use its bounding box.
        bb_short = np.minimum(w, v).min(axis=1)  # conservative box around the profile
        on_end = (np.atleast_1d(l) <= np.atleast_1d(Hc)) & \
                 (np.maximum(d, h) <= corner_max_length(a, c, bb_short))
        return np.squeeze(flat | on_end)

    # ---- construction from a product listing
    @classmethod
    def from_listing(cls, length, depth, height, arm_height, seat_depth, diagonal_depth,
                     leg_height=0.0, legs_removed=True, name="sofa", sd=0.0, hook_min_width=None):
        """Calibrate back thickness at the top so min profile width = diagonal depth.

        All inputs in cm. back_base = depth - seat_depth (back thickness at arm height).
        If legs are removed, heights drop by leg_height. Raises if the published
        diagonal depth is not reachable with this profile family.
        """
        drop = leg_height if legs_removed else 0.0
        H, ah = height - drop, arm_height - drop
        bb = depth - seat_depth

        def mk(bt):
            return cls(Measurement(length, sd, f"{name}.length"), Measurement(depth, sd, f"{name}.depth"),
                       Measurement(H, sd, f"{name}.height"), ah, bb, bt, name, hook_min_width)

        lo, hi = 0.0, bb  # min width grows with back_top
        if not (mk(lo).min_width() <= diagonal_depth <= mk(hi).min_width()):
            raise ValueError(f"{name}: diagonal depth {diagonal_depth:.1f} cm outside reachable "
                             f"[{mk(lo).min_width():.1f}, {mk(hi).min_width():.1f}]")
        for _ in range(40):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if mk(mid).min_width() < diagonal_depth else (lo, mid)
        return mk((lo + hi) / 2)
