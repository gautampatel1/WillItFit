"""Simulation study: thousands of virtual deliveries with realistic measurement error.

Purpose: give the paper statistical weight with a one-person team. The physical
benchmark (a handful of real paths) does two jobs: it validates the geometry against
real carries, and it MEASURES the capture error at pinch points per capture method.
This module takes that error model and runs the comparison at scale:

  1. Sample realistic US delivery paths: front door -> hallway -> side door into a room
     (door sizes, door on or off, hallway widths, head heights from common US practice).
  2. Sample products from the catalog with size jitter, so many cases sit near the limit.
  3. Truth = the engine on the TRUE geometry. Each capture method sees the geometry with
     its own heteroscedastic error (blank hallway walls and heights are harder than
     door jambs for video).
  4. Compare: rule of thumb, deterministic geometry, calibrated P(fit), P(fit) with
     abstention, and abstention followed by a TARGETED rescan of only the tightest pinch
     point (innovation 2) versus rescanning everything.

The default error model below is an ASSUMPTION until replaced by measured values:
    python -m willitfit.simulate --errors benchmark/error_model.json

Usage:
    python -m willitfit.simulate --paths 300 --out benchmark/sim
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path as FsPath

import numpy as np

from . import baselines
from .evaluate import evaluate, reliability_plot
from .geometry import Box, Doorway, HallwayTurn, Measurement, Path
from .runner import load_products
from .uncertainty import probability_of_fit

IN = 2.54

# 1-sigma error (cm) by capture method and measurement kind. ASSUMED until measured.
DEFAULT_ERRORS = {
    "tape": {"door_width": 0.3, "hall_width": 0.3, "height": 0.3},
    "lidar": {"door_width": 1.0, "hall_width": 1.5, "height": 1.5},
    "video": {"door_width": 2.0, "hall_width": 3.5, "height": 4.0},
}
RESCAN_METHOD = "lidar"  # what a targeted rescan of one pinch point achieves


def sample_path(rng):
    """True geometry of one delivery path (cm) and the kind of each measurement."""
    front_frame = rng.choice([30, 32, 36], p=[0.15, 0.35, 0.5]) * IN
    front_on = rng.random() < 0.7
    head = rng.choice([80, 78], p=[0.85, 0.15]) * IN
    bed_frame = rng.choice([28, 30, 32], p=[0.2, 0.35, 0.45]) * IN
    bed_on = rng.random() < 0.5
    hall = rng.uniform(86, 122)
    clear = lambda frame, on: frame - 2.6 - (4.4 if on else 0.0)  # noqa: E731
    true = {"front_clear": clear(front_frame, front_on), "front_height": head,
            "hall_width": hall, "bed_clear": clear(bed_frame, bed_on), "bed_height": head}
    kinds = {"front_clear": "door_width", "front_height": "height", "hall_width": "hall_width",
             "bed_clear": "door_width", "bed_height": "height"}
    return true, kinds


def build(vals: dict, sds: dict | None = None) -> Path:
    sds = sds or {}
    M = lambda k: Measurement(vals[k], sds.get(k, 0.0), k)  # noqa: E731
    return Path([
        Doorway(M("front_clear"), M("front_height"), slab_thickness=0.0, stop_depth=0.0,
                door_removed=True, name="front door"),
        HallwayTurn(M("hall_width"), M("bed_clear"), M("bed_height"), name="hall into room"),
    ])


def jitter_products(products, rng):
    """Catalog items with size jitter: boxes per dimension, profiles by uniform scale."""
    from .profile import ProfileBox
    out = []
    for r, obj, diag in products:
        if isinstance(obj, ProfileBox):
            s = rng.uniform(0.9, 1.1)
            o = ProfileBox(obj.length.mean * s, obj.width.mean * s, obj.height.mean * s,
                           obj.arm_height * s, obj.back_base * s, obj.back_top * s, obj.name,
                           obj.hook_min_width * s if obj.hook_min_width else None)
            out.append((r["product_id"], o, diag * s))
        else:
            d = [m.mean * rng.normal(1, 0.06) for m in (obj.length, obj.width, obj.height)]
            out.append((r["product_id"], Box(*d, name=obj.name), None))
    return out


def run(n_paths=300, errors=None, seed=0, n_mc=2000, out_dir="benchmark/sim", band=0.1):
    errors = errors or DEFAULT_ERRORS
    rng = np.random.default_rng(seed)
    catalog = load_products()
    rows = []
    for i in range(n_paths):
        true, kinds = sample_path(rng)
        truth_path = build(true)
        for pid, obj, diag in jitter_products(catalog, rng):
            passed = bool(np.all(truth_path.fits(obj, {})))
            for method, err in errors.items():
                sds = {k: err[kinds[k]] for k in true}
                meas = {k: true[k] + rng.normal(0, sds[k]) for k in true}
                mpath = build(meas, sds)
                rule = baselines.rule_of_thumb(build(meas), obj, diag)
                det = baselines.deterministic(build(meas), obj)
                pr = probability_of_fit(mpath, obj, n=n_mc, seed=int(rng.integers(1 << 30)))
                p = pr["P(fit)"]
                # Targeted rescan of the tightest segment's measurements only.
                p_after, n_rescanned = p, 0
                if band < p < 1 - band:
                    seg = min(("front door", "hall into room"), key=lambda s: pr[f"P({s})"])
                    keys = ["front_clear", "front_height"] if seg == "front door" else \
                        ["hall_width", "bed_clear", "bed_height"]
                    resd = errors[RESCAN_METHOD]
                    meas2, sds2 = dict(meas), dict(sds)
                    for k in keys:
                        if resd[kinds[k]] < sds[k]:
                            sds2[k] = resd[kinds[k]]
                            meas2[k] = true[k] + rng.normal(0, sds2[k])
                    n_rescanned = len(keys)
                    p_after = probability_of_fit(build(meas2, sds2), obj, n=n_mc,
                                                 seed=int(rng.integers(1 << 30)))["P(fit)"]
                rows.append({"path": i, "product_id": pid, "method": method, "passed": int(passed),
                             "rule_of_thumb": int(rule), "deterministic": int(det),
                             "p_fit": round(p, 4), "p_after_rescan": round(p_after, 4),
                             "n_rescanned": n_rescanned})
    out = FsPath(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "cases.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return summarize(rows, out, band)


def summarize(rows, out: FsPath, band=0.1):
    report, lines = {}, []
    methods = sorted({r["method"] for r in rows}, key=lambda m: ["tape", "lidar", "video"].index(m)
                     if m in ("tape", "lidar", "video") else 9)
    lines.append("| Capture | Method | False fit | False no-fit | Accuracy | Answered |")
    lines.append("|---|---|---|---|---|---|")
    for m in methods:
        R = [r for r in rows if r["method"] == m]
        passed = np.array([r["passed"] for r in R], bool)
        pred = {k: np.array([r[k] for r in R], bool) for k in ("rule_of_thumb", "deterministic")}
        pred["p_fit"] = np.array([r["p_fit"] for r in R])
        res = evaluate(pred, passed, abstain_band=band)
        after = np.array([r["p_after_rescan"] for r in R]) >= 0.5
        from .evaluate import rates
        rr = rates(after, passed)
        rr["coverage"] = 1.0
        n_targeted = sum(r["n_rescanned"] for r in R)
        n_full = sum(5 for r in R if band < r["p_fit"] < 1 - band)
        rr["measurements_retaken"] = n_targeted
        rr["measurements_if_full_rescan"] = n_full
        res["p_fit+targeted_rescan"] = rr
        report[m] = res
        reliability_plot(res["calibration"]["bins"], str(out / f"reliability_{m}.png"),
                         f"Simulated {m} capture (n={len(R)})")
        for k, label in (("rule_of_thumb", "Rule of thumb"), ("deterministic", "Deterministic geometry"),
                         ("p_fit@0.5", "P(fit) at 0.5"), ("p_fit@abstain", "P(fit), abstain if unsure"),
                         ("p_fit+targeted_rescan", "P(fit) + targeted rescan")):
            r = res[k]
            lines.append(f"| {m} | {label} | {r['false_fit_rate']:.3f} | {r['false_no_fit_rate']:.3f} | "
                         f"{r['accuracy']:.3f} | {r.get('coverage', 1.0):.2f} |")
        lines.append(f"| {m} | (calibration) | ECE {res['calibration']['ece']:.3f} | "
                     f"Brier {res['calibration']['brier']:.3f} | rescans: {n_targeted} targeted "
                     f"vs {n_full} full | |")
    md = "\n".join(lines)
    (out / "summary.md").write_text(md + "\n")
    (out / "report.json").write_text(json.dumps(report, indent=1, default=str))
    print(md)
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--paths", type=int, default=300)
    ap.add_argument("--errors", help="JSON error model (method -> kind -> sd cm)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--mc", type=int, default=2000)
    ap.add_argument("--out", default="benchmark/sim")
    a = ap.parse_args()
    errors = json.loads(open(a.errors).read()) if a.errors else None
    run(a.paths, errors, a.seed, a.mc, a.out)


if __name__ == "__main__":
    main()
