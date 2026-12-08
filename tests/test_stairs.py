"""Stair scenes, the stair prior and the StairFlight segment."""

import numpy as np
import pytest

from willitfit import Box, Measurement, Path
from willitfit.planner2d import passable, rect
from willitfit.stairs import StairFlight, StairScene, estimate_stair, stair_passable
from willitfit.uncertainty import probability_of_fit


def test_enclosed_band_limits_thickness():
    # Perpendicular clearance between nosing line and soffit is h * cos(pitch).
    r, t, h = 19.0, 26.0, 200.0
    band = h * np.cos(np.arctan(r / t))
    sc = StairScene(13, r, t, h, 300, 300, "enclosed")
    free, s, g = sc.polygons()
    sq = lambda a: rect(-a / 2, -a / 2, a / 2, a / 2)  # noqa: E731  (min width = a)
    assert passable(free, sq(band - 4), s, g, res=1.0, n_theta=90).passable
    assert not passable(free, sq(band + 4), s, g, res=1.0, n_theta=90).passable


def test_more_headroom_never_hurts():
    box_spring = Box(203.2, 152.4, 22.9)
    verdicts = [stair_passable(StairScene(13, 19.0, 26.0, h, 244, 244, "enclosed"), box_spring,
                               clear_width=80.0, res=2.0, n_theta=120) for h in (185, 195, 205, 215)]
    assert verdicts == sorted(verdicts)  # False... then True..., never back to False


def test_stair_prior_combines_readings_and_total_rise():
    rng = np.random.default_rng(0)
    readings = 18.5 + rng.normal(0, 1.5, 13)  # noisy per-step readings from video
    est = estimate_stair(13, readings, reading_sd=1.5, total_rise=13 * 18.5 + 0.4, total_rise_sd=1.0,
                         tread_readings=[26.1, 25.8, 26.3], total_run=12 * 26.0, total_run_sd=1.0)
    riser, sd = est["riser"]
    assert riser == pytest.approx(18.5, abs=0.3)
    assert sd < 1.5 / np.sqrt(13)  # tighter than the readings alone
    assert not est["flags"]


def test_stair_prior_flags_out_of_code():
    est = estimate_stair(10, [22.0, 22.3], reading_sd=0.3, tread_readings=[22.0], total_run=9 * 22.0)
    assert any("riser above" in f for f in est["flags"]) and any("tread below" in f for f in est["flags"])


def test_stairflight_segment_in_path():
    seg = StairFlight(13, Measurement(19.0, 0.5, "riser"), Measurement(26.0, 0.5, "tread"),
                      Measurement(195.0, 3.0, "headroom"), Measurement(80.0, 1.0, "width"),
                      kind="enclosed", name="stairs")
    p = probability_of_fit(Path([seg]), Box(203.2, 152.4, 22.9), n=24)
    assert 0.0 <= p["P(fit)"] <= 1.0 and "P(stairs)" in p
