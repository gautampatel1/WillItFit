"""Uncertainty layer (innovation 1) and pinch-point ranking (precursor to innovation 2).

probability_of_fit  : Monte Carlo over every measurement's uncertainty -> P(fit).
clearance_margin    : deterministic slack in cm (how much thicker the object could be).
rank_measurements   : which single measurement, if re-taken exactly, would most reduce
                      uncertainty about the verdict. This is the signal that will drive
                      the guided rescan loop once measurements come from reconstruction.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Dict, List

import numpy as np

from .geometry import Box, Measurement, Path


def _sample_values(ms: List[Measurement], n: int, rng) -> Dict[str, np.ndarray]:
    return {m.name: m.sample(n, rng) for m in ms}


def _is_slow(seg) -> bool:
    return bool(getattr(seg, "slow", False))


def _seg_measurements(seg, obj) -> List[Measurement]:
    return seg.measurements() + [d for d in (obj.length, obj.width, obj.height) if isinstance(d, Measurement)]


def slow_segment_probability(seg, obj, hand_clearance: float = 0.0) -> Dict[str, float]:
    """P(fit) for a planner-backed segment from its margin (one planner bisection).

    P = Phi(margin / sigma), sigma^2 = sum of the segment's and the object's measurement
    variances: each measurement error is assumed to move the margin one-for-one (an upper
    bound on its effect). This replaces Monte Carlo, which would need a planner run per
    sample; real trials test whether it is calibrated.
    """
    from scipy.stats import norm

    m = clearance_margin(Path([seg]), obj, lo=-20.0, hi=20.0, tol=0.5) - hand_clearance
    sigma = float(np.sqrt(sum(x.sd ** 2 for x in _seg_measurements(seg, obj))))
    p = float(m > 0) if sigma == 0 else float(norm.cdf(m / sigma))
    return {"p": p, "margin": m, "sigma": sigma}


def probability_of_fit(path: Path, obj: Box, n: int = 20000, seed: int = 0,
                       hand_clearance: float = 0.0, slow_info: Dict[str, dict] | None = None
                       ) -> Dict[str, float]:
    """Probability that `obj` passes `path`, overall and per segment.

    Closed-form segments: joint Monte Carlo over all their measurements (exact up to
    sampling). Planner-backed ("slow") segments: margin-based probability, treated as
    independent of the rest. Pass a dict as `slow_info` to receive their margins.
    """
    fast = [s for s in path.segments if not _is_slow(s)]
    slow = [s for s in path.segments if _is_slow(s)]
    out = {}
    p_total = 1.0
    if fast:
        fpath = Path(fast, name=path.name)
        rng = np.random.default_rng(seed)
        values = _sample_values(fpath.measurements(obj), n, rng)
        overall = fpath.fits(obj, values, inflate=hand_clearance)
        p_total = float(np.mean(np.broadcast_to(overall, (n,))))
        for name, ok in fpath.segment_fits(obj, values, inflate=hand_clearance).items():
            out[f"P({name})"] = float(np.mean(np.broadcast_to(ok, (n,))))
    for seg in slow:
        info = slow_segment_probability(seg, obj, hand_clearance)
        if slow_info is not None:
            slow_info[seg.name] = info
        out[f"P({seg.name})"] = info["p"]
        p_total *= info["p"]
    return {"P(fit)": p_total, **{k: out[f"P({s.name})"] for s in path.segments for k in [f"P({s.name})"]}}


def clearance_margin(path: Path, obj: Box, values=None, lo: float = -60.0,
                     hi: float = 60.0, tol: float = 0.01) -> float:
    """Largest d (cm) such that the object with every dimension grown by d still fits.

    Positive = slack, negative = how much too big. Uses nominal (mean) values unless
    `values` is given. Fitting is monotone in d, so bisection is exact up to `tol`.
    """
    values = values or {}

    def ok(d):
        return bool(np.all(path.fits(obj, values, inflate=d)))

    if not ok(lo):
        return lo
    if ok(hi):
        return hi
    while hi - lo > tol:
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if ok(mid) else (lo, mid)
    return lo


def rank_measurements(path: Path, obj: Box, n: int = 20000, seed: int = 0) -> List[dict]:
    """Rank measurements by how much re-taking them exactly would sharpen the verdict.

    For each measurement i we compare the verdict's Bernoulli variance p(1-p) with all
    uncertainties, against the expected variance when measurement i is known exactly
    (its sd set to 0 and its value drawn from its own distribution). The drop is the
    expected information gain of re-measuring i, in the variance sense.
    """
    ms = path.measurements(obj)
    rng = np.random.default_rng(seed)
    base = _sample_values(ms, n, rng)
    p0 = float(np.mean(np.broadcast_to(path.fits(obj, base), (n,))))
    var0 = p0 * (1 - p0)

    rows = []
    for m in ms:
        if m.sd <= 0:
            continue
        # Condition on m: draw K plausible true values, re-simulate the rest.
        k_vals = np.quantile(base[m.name], np.linspace(0.05, 0.95, 19))
        cond_var = []
        for v in k_vals:
            vals = dict(base)
            vals[m.name] = np.full(n, v)
            p = float(np.mean(np.broadcast_to(path.fits(obj, vals), (n,))))
            cond_var.append(p * (1 - p))
        gain = var0 - float(np.mean(cond_var))
        rows.append({"measurement": m.name, "sd_cm": m.sd, "variance_drop": max(gain, 0.0)})
    total = sum(r["variance_drop"] for r in rows) or 1.0
    for r in rows:
        r["share"] = r["variance_drop"] / total
    return sorted(rows, key=lambda r: r["variance_drop"], reverse=True)


def with_sd(m: Measurement, sd: float) -> Measurement:
    """Copy of a measurement with a different uncertainty (e.g. LiDAR vs plain video)."""
    return replace(m, sd=sd)
