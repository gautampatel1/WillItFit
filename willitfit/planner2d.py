"""General 2D motion planner: can a polygon object move from a start region to a goal
region through a polygonal free space, translating and rotating? (Exact up to the grid.)

Why: the closed forms in geometry.py cover boxes through doors and right-angle turns.
Real cases need more: a sofa stood on end passes a door by its side PROFILE (the
"diagonal depth" trick), stairs are a bend in the vertical plane with a headroom limit,
and some turns are not 90 degrees. Here the object is any polygon (a sofa's L-shaped
side profile, a box) and the space is any polygon (plan view of a doorway, side view of
a stairwell).

Method (configuration-space grid):
  1. Rasterise free space at `res` cm.
  2. For each of `n_theta` orientations, rasterise the rotated object and cross-correlate
     it with the obstacle grid (FFT): zero overlap = collision-free pose for the object's
     reference point at that cell.
  3. Stack the orientation layers into an (theta, y, x) volume, label 6-connected
     components (theta wraps around), and check whether one component touches both
     the start and goal regions.
Grid error is about one cell, so use res <= 1 cm for verdicts near the limit.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from matplotlib.path import Path as MplPath
from scipy import ndimage, signal


@dataclass
class Result:
    passable: bool
    res: float
    n_theta: int
    free_fraction: float


def _raster(poly_xy: np.ndarray, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """Cells whose centres lie inside a polygon (or list of polygons)."""
    X, Y = np.meshgrid(xs, ys)
    pts = np.c_[X.ravel(), Y.ravel()]
    polys = poly_xy if isinstance(poly_xy, (list, tuple)) else [poly_xy]
    inside = np.zeros(len(pts), bool)
    for p in polys:
        inside |= MplPath(np.asarray(p, float)).contains_points(pts, radius=1e-9)
    return inside.reshape(len(ys), len(xs))


def rotate(poly: np.ndarray, theta: float) -> np.ndarray:
    c, s = np.cos(theta), np.sin(theta)
    return np.asarray(poly, float) @ np.array([[c, s], [-s, c]])


def passable(free_polys, obj_poly, start_poly, goal_poly, res: float = 1.0,
             n_theta: int = 180, theta_period: float = np.pi, inflate: float = 0.0,
             obstacles=None) -> Result:
    """Is there a collision-free motion from start to goal?

    free_polys: polygon or list of polygons (cm) whose union is the free space.
    obj_poly:   object outline in its own frame; the reference point is (0, 0).
    start_poly, goal_poly: regions the reference point must reach (any orientation).
    theta_period: pi for centrally symmetric objects (boxes), 2*pi otherwise.
    inflate:    grow the object by this many cm (clearance margin search).
    obstacles:  optional list of polygons removed from the free space (e.g. an open door slab).
    """
    obj = np.asarray(obj_poly, float)
    if inflate:
        from shapely.geometry import Polygon
        obj = np.asarray(Polygon(obj).buffer(inflate, join_style=2).exterior.coords)[:-1]
    free_list = free_polys if isinstance(free_polys, (list, tuple)) and np.ndim(free_polys[0]) == 2 \
        else [free_polys]
    allpts = np.vstack([np.asarray(p, float) for p in free_list])
    x0, y0 = allpts.min(0) - 2 * res
    x1, y1 = allpts.max(0) + 2 * res
    xs, ys = np.arange(x0, x1, res) + res / 2, np.arange(y0, y1, res) + res / 2
    blocked = ~_raster(free_list, xs, ys)
    if obstacles:
        blocked |= _raster(list(obstacles), xs, ys)
    obstacle = blocked.astype(np.float32)

    r = np.max(np.linalg.norm(obj, axis=1)) + res
    k = int(np.ceil(r / res))
    kx = (np.arange(-k, k + 1)) * res
    thetas = np.arange(n_theta) * theta_period / n_theta
    vol = np.zeros((n_theta, len(ys), len(xs)), bool)
    for i, th in enumerate(thetas):
        K = _raster(rotate(obj, th), kx, kx).astype(np.float32)
        overlap = signal.correlate(obstacle, K, mode="same", method="fft")
        vol[i] = overlap < 0.5

    start = _raster(np.asarray(start_poly, float), xs, ys)
    goal = _raster(np.asarray(goal_poly, float), xs, ys)
    free_fraction = float(vol.mean())
    reach = flood(vol, vol & start[None])
    return Result(bool(np.any(reach & goal[None])), res, n_theta, free_fraction)


def flood(vol: np.ndarray, seeds: np.ndarray) -> np.ndarray:
    """6-connected flood fill through free (theta, y, x) cells, with theta wrapping.

    Uses boolean propagation (no label array), so memory stays at a few booleans per cell.
    """
    struct = ndimage.generate_binary_structure(3, 1)
    reach = ndimage.binary_propagation(seeds, structure=struct, mask=vol)
    while True:  # carry reachability across the theta seam until nothing changes
        new = reach.copy()
        new[0] |= reach[-1] & vol[0]
        new[-1] |= reach[0] & vol[-1]
        if np.array_equal(new, reach):
            return reach
        reach = ndimage.binary_propagation(new, structure=struct, mask=vol)


def margin(free_polys, obj_poly, start_poly, goal_poly, lo=-15.0, hi=15.0, tol=0.5, **kw) -> float:
    """Largest inflation (cm) of the object outline that still passes (bisection)."""
    ok = lambda d: passable(free_polys, obj_poly, start_poly, goal_poly, inflate=d, **kw).passable  # noqa: E731
    if not ok(lo):
        return lo
    if ok(hi):
        return hi
    while hi - lo > tol:
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if ok(mid) else (lo, mid)
    return lo


# ----------------------------------------------------------------- scene builders


def rect(x0, y0, x1, y1):
    return np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], float)


def doorway_plan(clear_width: float, jamb_depth: float = 11.5, room: float = 260.0):
    """Plan view of a wall with one opening: two rooms joined by a W x jamb_depth gap.

    Returns (free_polys, start_region, goal_region). The wall lies along y in [0, jamb_depth].
    """
    half = room / 2
    free = [rect(-half, -room, half, 0.0), rect(-clear_width / 2, -0.01, clear_width / 2, jamb_depth + 0.01),
            rect(-half, jamb_depth, half, jamb_depth + room)]
    start = rect(-half, -room, half, -room * 0.55)
    goal = rect(-half, jamb_depth + room * 0.55, half, jamb_depth + room)
    return free, start, goal


def door_slab(clear_width: float, jamb_depth: float = 11.5, slab: float = 4.4,
              door_width: float | None = None, hinge: str = "left"):
    """Obstacle polygon for a door left on its hinges, opened 90 degrees into the goal room.

    The slab stands against the hinge-side edge of the clear opening and sticks into the
    room by the door's width (default: clear width + slab + 2.6 cm of stops).
    """
    door_width = door_width or clear_width + slab + 2.6
    x = -clear_width / 2 - slab if hinge == "left" else clear_width / 2
    return rect(x, jamb_depth, x + slab, jamb_depth + door_width)


def hall_to_door_plan(hall_width: float, clear_width: float, jamb_depth: float = 11.5,
                      hall_length: float = 500.0, room: float = 300.0, door_offset: float = 0.0):
    """Plan view: a hallway along x with a door in its side wall leading into a room.

    The door centre sits at x = door_offset; the hallway extends hall_length/2 each way.
    Start: the far left end of the hallway. Goal: the back half of the room.
    """
    a, h = hall_width, hall_length / 2
    free = [rect(-h, 0, h, a),
            rect(door_offset - clear_width / 2, a - 0.01, door_offset + clear_width / 2, a + jamb_depth + 0.01),
            rect(door_offset - room / 2, a + jamb_depth, door_offset + room / 2, a + jamb_depth + room)]
    start = rect(-h, 0, -h + 0.3 * h, a)
    goal = rect(door_offset - room / 2, a + jamb_depth + 0.5 * room, door_offset + room / 2,
                a + jamb_depth + room)
    return free, start, goal


def corner_plan(arm_in: float, arm_out: float, length: float = 520.0):
    """Plan view of a right-angle hallway turn (same convention as geometry.py).

    Start and goal sit mid-arm, far enough from the corner and the arm ends that an object
    up to about 240 cm long can be placed there without touching either.
    """
    free = [rect(0, 0, length, arm_in), rect(0, 0, arm_out, length)]
    start = rect(length * 0.5, 0, length * 0.62, arm_in)
    goal = rect(0, length * 0.5, arm_out, length * 0.62)
    return free, start, goal
