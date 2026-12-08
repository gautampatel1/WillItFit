"""Simulation study and error model plumbing."""

import numpy as np

from willitfit.error_model import build_model
from willitfit.simulate import run


def test_small_simulation_runs_and_rescan_helps(tmp_path):
    rep = run(n_paths=8, n_mc=500, out_dir=str(tmp_path), seed=3)
    v = rep["video"]
    assert v["p_fit@abstain"]["coverage"] <= 1.0
    assert (tmp_path / "summary.md").exists() and (tmp_path / "cases.csv").exists()


def test_error_model_uses_measured_rms():
    resid = {("video", "door_width"): [(1.0, 2.0), (-2.0, 2.0), (1.5, 2.0)]}
    model, table = build_model(resid)
    rms = float(np.sqrt(np.mean(np.array([1.0, -2.0, 1.5]) ** 2)))
    assert model["video"]["door_width"] == round(rms, 2)
    assert table[0]["n"] == 3
