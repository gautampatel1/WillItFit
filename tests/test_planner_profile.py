"""2D planner and sofa profile model."""

import numpy as np
import pytest

from willitfit import Doorway, Path
from willitfit.geometry import corner_max_length
from willitfit.planner2d import corner_plan, passable, rect
from willitfit.profile import ProfileBox
from willitfit.runner import load_products
from willitfit.uncertainty import clearance_margin

IN = 2.54


def test_planner_matches_analytic_corner():
    a = c = 100.0
    b = 60.0
    Lm = float(corner_max_length(a, c, b))
    free, s, g = corner_plan(a, c)
    assert passable(free, rect(-(Lm - 3) / 2, -b / 2, (Lm - 3) / 2, b / 2), s, g).passable
    assert not passable(free, rect(-(Lm + 3) / 2, -b / 2, (Lm + 3) / 2, b / 2), s, g).passable


def test_profile_calibrates_to_published_diagonal_depth():
    p = ProfileBox.from_listing(83.5 * IN, 39 * IN, 37 * IN, 23 * IN, 23 * IN, 31 * IN, 5 * IN)
    assert p.min_width() == pytest.approx(31 * IN, abs=0.1)
    assert 0 < p.back_top < p.back_base


def test_diagonal_depth_decides_lengthwise_door_passage():
    # Published 31 in diagonal depth vs a 32 in door with the door removed (31 in clear):
    # right at the limit, so the clearance margin is ~0.
    p = ProfileBox.from_listing(83.5 * IN, 39 * IN, 37 * IN, 23 * IN, 23 * IN, 31 * IN, 5 * IN)
    route = Path([Doorway(32 * IN, 80 * IN, door_removed=True)])
    assert clearance_margin(route, p) == pytest.approx(0.0, abs=0.6)
    # Same sofa as a plain box (39 x 37 in cross-section) fails by a wide margin.
    assert clearance_margin(route, p) - (78.74 - 37 * IN) > 10


def test_hook_widths_are_narrower_than_diagonal_depth():
    for r, obj, _ in load_products():
        if hasattr(obj, "hook_min_width") and obj.hook_min_width:
            assert obj.hook_min_width < obj.min_width()


def test_profile_probability_vectorises():
    from willitfit.uncertainty import probability_of_fit
    prods = {r["product_id"]: o for r, o, _ in load_products()}
    route = Path([Doorway(32 * IN, 80 * IN, door_removed=True)])
    p = probability_of_fit(route, prods["PR02"], n=4000)["P(fit)"]
    assert 0.2 < p < 0.8  # borderline case: genuinely uncertain


def test_door_turn_planner_is_less_conservative_than_closed_form():
    # Loveseat stood on end, 36 in hall into a 31 in clear door: the closed form (door as
    # an endless corridor) says no; with a room behind the door the planner finds the hook.
    from willitfit import HallwayTurn
    from willitfit.doorturn import door_turn_ok
    prods = {r["product_id"]: o for r, o, _ in load_products()}
    p = prods["PR03"]
    assert not bool(HallwayTurn(36 * IN, 31 * IN, 80 * IN).fits(p, {}))
    assert door_turn_ok(p, {}, 36 * IN, 31 * IN, 80 * IN)
    # And the planner never rejects what the closed form accepts.
    assert door_turn_ok(prods["PR05"], {}, 36 * IN, 31 * IN, 80 * IN)


def test_open_door_slab_is_an_obstacle():
    from willitfit.planner2d import door_slab, doorway_plan
    W = 80.0
    f, s, g = doorway_plan(W)
    box = rect(-60, -10, 60, 10)  # 120 x 20 board must swing in the room after the jamb
    assert passable(f, box, s, g, res=1.0, n_theta=90).passable
    slab = door_slab(W)
    assert passable(f, box, s, g, res=1.0, n_theta=90, obstacles=[slab]).free_fraction < \
        passable(f, box, s, g, res=1.0, n_theta=90).free_fraction
