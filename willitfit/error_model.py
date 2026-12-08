"""Measure capture error per method and measurement kind, from your own paths.

Compares every reconstruction measurement (data/<path>/<method>/measurements.csv) with
the tape value for the same pinch point (benchmark/pinch_points.csv) and reports bias
and RMS error per (method, kind). The JSON it writes is the error model for the
simulation study, replacing the assumed values:

    python -m willitfit.error_model --data data
    python -m willitfit.simulate --errors benchmark/error_model.json

It also reports how well each method's OWN uncertainty estimate (sd_cm) predicts its
actual error (z-score spread ~1 means honest error bars), which is RQ2 evidence.
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from .runner import ROOT, load_tape

KIND = {"clear_width": "door_width", "frame_width": "door_width",
        "arm_width": "hall_width", "stair_width": "hall_width",
        "frame_height": "height", "clear_height": "height", "headroom": "height",
        "riser": "step", "tread": "step"}
FLOOR = {"door_width": 0.3, "hall_width": 0.3, "height": 0.3, "step": 0.3}


def collect(data_dir: str):
    resid = defaultdict(list)  # (method, kind) -> [(error, reported sd)]
    for f in glob.glob(str(Path(data_dir) / "*" / "*" / "measurements.csv")):
        for r in csv.DictReader(open(f)):
            tape = load_tape(r["path_id"])
            key = f"{r['pinch_id']}.{r['measure']}"
            if key not in tape or r["measure"] not in KIND:
                continue
            err = float(r["value_cm"]) - tape[key][0]
            resid[(r["method"], KIND[r["measure"]])].append((err, float(r["sd_cm"])))
    return resid


def build_model(resid, min_n=3):
    model, table = {"tape": dict(FLOOR)}, []
    for (method, kind), vals in sorted(resid.items()):
        e = np.array([v[0] for v in vals])
        s = np.array([max(v[1], 1e-6) for v in vals])
        rms = float(np.sqrt(np.mean(e ** 2)))
        z = float(np.std(e / s)) if len(e) > 1 else float("nan")
        table.append({"method": method, "kind": kind, "n": len(e), "bias_cm": round(float(e.mean()), 2),
                      "rms_cm": round(rms, 2), "z_spread": round(z, 2)})
        if len(e) >= min_n:
            model.setdefault(method, {})[kind] = round(max(rms, 0.3), 2)
    return model, table


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default="data")
    ap.add_argument("--out", default=str(ROOT / "benchmark" / "error_model.json"))
    a = ap.parse_args()
    model, table = build_model(collect(a.data))
    print(f"{'method':<10}{'kind':<12}{'n':>4}{'bias':>8}{'RMS':>8}{'z spread':>10}")
    for t in table:
        print(f"{t['method']:<10}{t['kind']:<12}{t['n']:>4}{t['bias_cm']:>+8.2f}{t['rms_cm']:>8.2f}{t['z_spread']:>10.2f}")
    # Fill kinds with too few samples from the default assumptions, and say so.
    from .simulate import DEFAULT_ERRORS
    for m, kinds in DEFAULT_ERRORS.items():
        for k, v in kinds.items():
            if k not in model.get(m, {}):
                model.setdefault(m, {})[k] = v
                print(f"  note: {m}/{k} has fewer than 3 samples; using the assumed {v} cm")
    Path(a.out).write_text(json.dumps(model, indent=1))
    print(f"-> {a.out}")


if __name__ == "__main__":
    main()
