"""Evaluation metrics on synthetic trials with a known truth."""

import numpy as np
from scipy.stats import norm

from willitfit.evaluate import ece, evaluate, rates


def synthetic(n=400, sd=3.0, seed=0):
    rng = np.random.default_rng(seed)
    true_margin = rng.uniform(-8, 8, n)  # cm; borderline-heavy, as the benchmark is
    measured = true_margin + rng.normal(0, sd, n)
    passed = true_margin > 0
    p_fit = norm.cdf(measured / sd)  # calibrated by construction
    return {"rule_of_thumb": measured + 4 > 0,  # optimistic rule
            "deterministic": measured > 0,
            "p_fit": p_fit}, passed


def test_rates_basic():
    r = rates(np.array([1, 1, 0, 0]), np.array([1, 0, 0, 1]))
    assert r["accuracy"] == 0.5 and r["false_fit_rate"] == 0.5 and r["false_no_fit_rate"] == 0.5


def test_calibrated_probabilities_have_low_ece():
    pred, passed = synthetic()
    e, _ = ece(pred["p_fit"], passed.astype(float))
    assert e < 0.08


def test_optimistic_rule_has_more_false_fits():
    pred, passed = synthetic()
    res = evaluate(pred, passed)
    assert res["rule_of_thumb"]["false_fit_rate"] > res["deterministic"]["false_fit_rate"]
    m = res["p_fit@matched"]
    assert m["false_no_fit_rate"] <= res["deterministic"]["false_no_fit_rate"] + 1e-9


def test_heteroscedastic_uncertainty_is_where_p_fit_wins():
    # Half the cases measured well (sd 1 cm), half badly (sd 5 cm): P(fit) uses the sd,
    # the deterministic margin cannot, and abstaining on uncertain cases cuts false fits.
    rng = np.random.default_rng(1)
    n = 2000
    m = rng.uniform(-8, 8, n)
    sd = np.where(rng.random(n) < 0.5, 1.0, 5.0)
    meas = m + rng.normal(0, sd)
    passed = m > 0
    pred = {"rule_of_thumb": meas + 4 > 0, "deterministic": meas > 0, "p_fit": norm.cdf(meas / sd)}
    res = evaluate(pred, passed)
    assert res["p_fit@abstain"]["false_fit_rate"] < 0.5 * res["deterministic"]["false_fit_rate"]
    assert res["p_fit@abstain"]["coverage"] > 0.5
