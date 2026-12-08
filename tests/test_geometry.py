"""Checks the closed-form geometry against brute force, so later work can trust it."""

import numpy as np
import pytest

from willitfit.geometry import Box, Doorway, HallwayTurn, Path, corner_max_length, rect_fits_in_rect


# ------------------------------------------------------------ brute-force references


def brute_rect_in_rect(p, q, A, B, n=20001):
    """Search rotation angles: the rotated bounding box must fit inside A x B."""
    alpha = np.linspace(0, np.pi / 2, n)
    bw = p * np.cos(alpha) + q * np.sin(alpha)
    bh = p * np.sin(alpha) + q * np.cos(alpha)
    return bool(np.any((bw <= A + 1e-9) & (bh <= B + 1e-9)))


def brute_corner_passes(L, b, a, c, step=0.5, n_angles=181, extent=300.0):
    """Can an L x b rectangle get from the +x arm (width a) into the +y arm (width c)?

    Free space: {x >= 0, 0 <= y <= a} U {0 <= x <= c, y >= 0}. For every heading in
    [0, 90] deg we search a grid of positions for one where the rectangle lies inside
    the free space (separating-axis test against the forbidden quadrant x > c, y > a).
    The turn is possible iff every heading has a feasible position.
    """
    xs = np.arange(0, extent, step)
    PX, PY = np.meshgrid(xs, xs, indexing="ij")
    PX, PY = PX.ravel(), PY.ravel()
    for phi in np.linspace(0, np.pi / 2, n_angles):
        u = np.array([-np.cos(phi), np.sin(phi)])  # long axis
        nrm = np.array([np.sin(phi), np.cos(phi)])  # thickness direction
        offs = np.array([[0, 0], L * u, b * nrm, L * u + b * nrm])
        cx = PX[:, None] + offs[:, 0][None, :]
        cy = PY[:, None] + offs[:, 1][None, :]
        inside_quadrant = (cx.min(1) >= -1e-9) & (cy.min(1) >= -1e-9)
        sep = (cx.max(1) <= c + 1e-9) | (cy.max(1) <= a + 1e-9)
        proj = cx * nrm[0] + cy * nrm[1]
        sep |= proj.max(1) <= nrm[0] * c + nrm[1] * a + 1e-9
        if not np.any(inside_quadrant & sep):
            return False
    return True


# ------------------------------------------------------------------------- tests


def test_thin_ladder_classic():
    # Two 1 m corridors: a zero-thickness ladder maxes out at 2*sqrt(2) m.
    assert corner_max_length(100.0, 100.0, 0.0) == pytest.approx(200 * np.sqrt(2), abs=0.05)


def test_symmetric_corner_closed_form():
    # Symmetric case has its minimum at 45 deg: 2*sqrt(2)*a - 2*b.
    a, b = 100.0, 60.0
    assert corner_max_length(a, a, b) == pytest.approx(2 * np.sqrt(2) * a - 2 * b, abs=0.05)


@pytest.mark.parametrize("a,c,b", [(100.0, 100.0, 60.0), (90.0, 76.0, 50.0), (110.0, 82.0, 40.0)])
def test_corner_matches_brute_force(a, c, b):
    Lmax = float(corner_max_length(a, c, b))
    assert brute_corner_passes(Lmax - 3.0, b, a, c)
    assert not brute_corner_passes(Lmax + 3.0, b, a, c)


def test_too_thick_never_turns():
    assert np.isneginf(corner_max_length(80.0, 90.0, 85.0))


def test_carver_matches_brute_force():
    rng = np.random.default_rng(1)
    for _ in range(400):
        A, B = rng.uniform(50, 220, 2)
        p, q = rng.uniform(20, 240, 2)
        assert bool(rect_fits_in_rect(p, q, A, B)) == brute_rect_in_rect(p, q, A, B), (p, q, A, B)


def test_door_slab_matters():
    # 76 cm-deep object, 81.3 cm (32 in) frame: fits only with the door taken off.
    obj = Box(200, 76, 90)
    on_hinges = Doorway(81.3, 203.0)
    removed = Doorway(81.3, 203.0, door_removed=True)
    assert not bool(on_hinges.fits(obj, {}))
    assert bool(removed.fits(obj, {}))


def test_turn_uses_standing_on_end():
    # A long, low bench cannot turn flat in a tight corner but can turn standing on end.
    obj = Box(230, 45, 45)
    tight = HallwayTurn(80, 80, 244)
    low = HallwayTurn(80, 80, 200)
    assert bool(tight.fits(obj, {}))
    assert not bool(low.fits(obj, {}))


def test_path_requires_every_segment():
    obj = Box(213, 94, 86)
    p = Path([Doorway(91.4, 203.2, door_removed=True), HallwayTurn(80, 80, 244)])
    seg = p.segment_fits(obj)
    assert bool(p.fits(obj)) == all(bool(v) for v in seg.values())
