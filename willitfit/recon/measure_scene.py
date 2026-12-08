"""Turn annotations into pinch-point measurements with uncertainty.

Reads scene.npz, annotations.json and (if present) scale.json from the same folder and
writes measurements.csv: one row per (pinch id, measure), pooled across views.

Usage:
    python -m willitfit.recon.measure_scene SCENE.npz --path-id H01 --method video
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from .measure import combine_views, measure_gap, points_in_polygon

FIELDS = ["path_id", "pinch_id", "measure", "method", "value_cm", "sd_cm", "within_sd_cm",
          "between_sd_cm", "n_views", "sd_is_lower_bound", "max_angle_deg", "scale", "warning"]


def measure_scene(scene_path: str, path_id: str, method: str):
    scene_path = Path(scene_path)
    s = np.load(scene_path, allow_pickle=True)
    pts3d, valid = s["pts3d"], s["valid"]
    ann = json.loads(scene_path.with_name("annotations.json").read_text())
    scale_file = scene_path.with_name("scale.json")
    scale, scale_sd = 1.0, 0.0
    if scale_file.exists():
        sc = json.loads(scale_file.read_text())
        scale, scale_sd = sc["scale"], sc.get("scale_sd") or 0.0

    groups = defaultdict(list)
    for a in ann:
        groups[(a["pinch_id"], a["measure"])].append(a)

    rows = []
    for (pid, meas), items in sorted(groups.items()):
        ests = []
        for a in items:
            v = a["view"]
            pa = points_in_polygon(pts3d[v], valid[v], a["poly_a"])
            pb = points_in_polygon(pts3d[v], valid[v], a["poly_b"])
            try:
                ests.append(measure_gap(pa, pb))
            except ValueError as e:
                print(f"  skip {pid}/{meas} view {v}: {e}")
        if not ests:
            continue
        c = combine_views(ests, scale, scale_sd)
        warn = []
        if c.sd_is_lower_bound:
            warn.append("single view: sd is a lower bound")
        if c.max_angle_deg > 10:
            warn.append(f"surfaces {c.max_angle_deg:.0f} deg from parallel: check outlines")
        rows.append({"path_id": path_id, "pinch_id": pid, "measure": meas, "method": method,
                     "value_cm": round(c.mean_cm, 2), "sd_cm": round(c.sd_cm, 2),
                     "within_sd_cm": round(c.within_sd_cm, 2), "between_sd_cm": round(c.between_sd_cm, 2),
                     "n_views": c.n_views, "sd_is_lower_bound": c.sd_is_lower_bound,
                     "max_angle_deg": round(c.max_angle_deg, 1), "scale": round(scale, 4),
                     "warning": "; ".join(warn)})

    out = scene_path.with_name("measurements.csv")
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print(f"{r['pinch_id']:>4} {r['measure']:<13} {r['value_cm']:7.1f} +/- {r['sd_cm']:.1f} cm"
              f"  ({r['n_views']} views) {r['warning']}")
    print(f"-> {out}")
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene")
    ap.add_argument("--path-id", required=True)
    ap.add_argument("--method", default="video", help="video | short | lidar")
    a = ap.parse_args()
    measure_scene(a.scene, a.path_id, a.method)


if __name__ == "__main__":
    main()
