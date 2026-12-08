"""Baselines from Section 6 of the proposal. Each mirrors something people use today.

rule_of_thumb   : delivery-company measuring guides. Compares single object dimensions
                  (depth, diagonal depth, height) against the listed door frame width
                  and the hallway width. It ignores object length in turns, the door
                  slab, and measurement error. This is the approach we expect to give
                  confident wrong "fits" near the limit (RQ1 in the proposal).
deterministic   : our exact geometry run on the nominal measurements with no uncertainty;
                  what a careful engineer with a LiDAR mesh would build naively.
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from .geometry import Box, Doorway, HallwayTurn, Path, _value


def rule_of_thumb(path: Path, obj: Box, diagonal_depth: Optional[float] = None) -> bool:
    """Approximation of common 'will my sofa fit' measuring guides.

    Doorway: fits if the object's depth (or diagonal depth, when given) is less than the
    door frame width and its shortest dimension is less than the frame height.
    Hallway turn: fits if the object's depth is less than both arm widths and its
    height is below the clear height. Object length is never checked.
    """
    nominal = {}
    l, w, h = (float(v) for v in obj.dims(nominal))
    depth = min(l, w)
    if diagonal_depth is not None:
        depth = min(depth, diagonal_depth)
    for seg in path.segments:
        if isinstance(seg, Doorway):
            if not (depth < _value(seg.frame_width, nominal) and
                    min(l, w, h) < _value(seg.frame_height, nominal)):
                return False
        elif isinstance(seg, HallwayTurn):
            if not (depth < min(_value(seg.arm_in, nominal), _value(seg.arm_out, nominal))
                    and h < _value(seg.clear_height, nominal)):
                return False
    return True


def deterministic(path: Path, obj: Box) -> bool:
    """Exact geometry on nominal measurements, no uncertainty."""
    return bool(np.all(path.fits(obj, {})))
