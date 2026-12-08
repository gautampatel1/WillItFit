"""Fill hook_min_width_cm in products.csv for every profile (sofa) product.

For each calibrated side profile, bisect the narrowest door (11.5 cm jamb) that the
2D planner can move the profile through with rotation (sofa stood on end, "hooking"
it through). Identical profiles are computed once. Takes about 1 minute per profile.

Usage:  python -m benchmark.compute_hook_widths
"""

import csv
from pathlib import Path

import numpy as np

from willitfit.planner2d import doorway_plan, passable
from willitfit.runner import load_products

JAMB = 11.5


def hook_min_width(profile, res=0.5, tol=0.6):
    xs, ys = profile.vertices({})
    poly = np.c_[xs[0], ys[0]]
    poly = poly - poly.mean(0)
    lo, hi = 30.0, profile.min_width() + 1.0
    while hi - lo > tol:
        mid = (lo + hi) / 2
        f, s, g = doorway_plan(mid, jamb_depth=JAMB)
        ok = passable(f, poly, s, g, res=res, n_theta=360, theta_period=2 * np.pi).passable
        lo, hi = (lo, mid) if ok else (mid, hi)
    return round(hi, 1)


def main():
    csv_path = Path(__file__).with_name("products.csv")
    rows = list(csv.DictReader(open(csv_path)))
    fields = list(rows[0].keys())
    if "hook_min_width_cm" not in fields:
        fields.insert(fields.index("leg_height_cm") + 1, "hook_min_width_cm")
    cache = {}
    for (r, obj, _), row in zip(load_products(csv_path, profiles=True), rows):
        row.setdefault("hook_min_width_cm", "")
        if not hasattr(obj, "vertices"):
            continue
        key = (round(float(obj.width.mean), 2), round(float(obj.height.mean), 2),
               obj.arm_height, obj.back_base, round(obj.back_top, 3))
        if key not in cache:
            cache[key] = hook_min_width(obj)
        row["hook_min_width_cm"] = cache[key]
        print(f"{r['product_id']}: diagonal depth {obj.min_width():.1f} cm, "
              f"hook min door width {cache[key]:.1f} cm")
    w = csv.DictWriter(open(csv_path, "w", newline=""), fieldnames=fields)
    w.writeheader()
    w.writerows(rows)


if __name__ == "__main__":
    main()
