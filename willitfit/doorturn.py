"""Planner-backed check for turning from a hallway through a side door into a room.

The closed-form corner in geometry.py treats the door as an endless corridor, which is
conservative: past the jamb there is a whole room to rotate in. Here the 2D planner
solves the real plan view (hallway, door opening with jamb depth, room) for every way the
object can be carried with its vertical extent under the clear height:
  * a box with each of its dimensions vertical (footprint = the other two);
  * a profile object (sofa) stood on end (footprint = its side profile, so it can hook);
  * a profile object carried lengthwise and rolled (footprint = length x thinnest width).
The cheap closed form is tried first; the planner only runs when it says no.
"""

from __future__ import annotations

import numpy as np

from .geometry import _value, corner_max_length
from .planner2d import hall_to_door_plan, passable, rect


def _footprints(obj, values, H, inflate):
    """(polygon, theta_period) footprints whose vertical extent fits under H."""
    l, w, h = (float(np.atleast_1d(x)[0]) for x in obj.dims(values, inflate))
    out = []
    if hasattr(obj, "vertices"):
        if l <= H:  # stood on end: the side profile is the footprint
            xs, ys = obj.vertices(values, inflate)
            poly = np.c_[xs[0], ys[0]]
            out.append((poly - poly.mean(0), 2 * np.pi))
        wid, ver = obj.extents(values, inflate)
        ok = ver[0] <= H
        if ok.any():
            b = float(wid[0][ok].min())
            out.append((rect(-l / 2, -b / 2, l / 2, b / 2), np.pi))
    else:
        for vert, f1, f2 in ((h, l, w), (w, l, h), (l, w, h)):
            if vert <= H:
                out.append((rect(-f1 / 2, -f2 / 2, f1 / 2, f2 / 2), np.pi))
    # smallest footprints first: most likely to pass, so we can stop early
    return sorted(out, key=lambda fp: np.ptp(fp[0], axis=0).prod())


def door_turn_ok(obj, values, a, c, H, inflate=0.0, jamb_depth=11.5, res=1.0, n_theta=180):
    """Scalar verdict for one set of values (a: hall width, c: door clear width)."""
    a, c, H = float(a), float(c), float(H)
    # Closed form first (conservative): if it passes, the real turn passes too.
    if hasattr(obj, "turn_ok"):
        if bool(np.all(obj.turn_ok(a, c, H, values, inflate))):
            return True
    else:
        l, w, h = (float(np.atleast_1d(x)[0]) for x in obj.dims(values, inflate))
        for vert, f1, f2 in ((h, l, w), (w, l, h), (l, w, h)):
            L, b = max(f1, f2), min(f1, f2)
            if vert <= H and L <= float(corner_max_length(a, c, b)):
                return True
    for poly, period in _footprints(obj, values, H, inflate):
        span = float(np.max(np.linalg.norm(poly, axis=1))) * 2  # footprint diameter
        free, start, goal = hall_to_door_plan(a, c, jamb_depth, hall_length=max(300.0, 2.6 * span),
                                              room=max(200.0, 1.3 * span))
        if passable(free, poly, start, goal, res=res, n_theta=n_theta if period == np.pi else 2 * n_theta,
                    theta_period=period).passable:
            return True
    return False
