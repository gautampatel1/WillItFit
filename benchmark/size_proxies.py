"""Size box proxies so a solo trial on a measured path is informative.

Easy cases teach nothing: every method gets them right. For each box product in the
catalog, this scales its proportions so the engine's clearance margin on YOUR path hits
chosen targets (default -3, 0 and +3 cm). Cut those boxes, carry them, record pass/fail.
A proxy at 0 cm is the sharpest test of the geometry; -3/+3 bracket it.

Run it after the path's tape measurements are in benchmark/pinch_points.csv:
    python -m benchmark.size_proxies benchmark/paths/H01.json --targets -3 0 3
"""

import argparse
import json
from pathlib import Path

from willitfit import Box, clearance_margin
from willitfit.runner import build_path, load_products, load_tape


def scale_for_margin(path, base_dims, target, lo=0.3, hi=2.5, tol=1e-4):
    """Scale factor s so that a box of base_dims * s has clearance margin == target."""
    def m(s):
        return clearance_margin(path, Box(*(d * s for d in base_dims)), lo=-40, hi=40, tol=0.05)
    if m(lo) < target or m(hi) > target:
        return None
    while hi - lo > tol:
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if m(mid) >= target else (lo, mid)
    return lo


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("spec")
    ap.add_argument("--targets", type=float, nargs="+", default=[-3.0, 0.0, 3.0])
    a = ap.parse_args()
    spec = json.loads(Path(a.spec).read_text())
    path = build_path(spec, load_tape(spec["path_id"]))
    print(f"Proxy sizes for path {spec['path_id']} (cm, length x depth x height)\n")
    for r, obj, _ in load_products(profiles=False):
        if r["category"] not in ("dresser", "bookcase", "box spring", "sofa"):
            continue
        base = [m.mean for m in (obj.length, obj.width, obj.height)]
        cells = []
        for t in a.targets:
            s = scale_for_margin(path, base, t)
            cells.append("n/a" if s is None else " x ".join(f"{d * s:.1f}" for d in base) + f"  (x{s:.2f})")
        print(f"{r['product_id']} {r['product_name'][:28]:<28}")
        for t, c in zip(a.targets, cells):
            print(f"    margin {t:+.0f} cm: {c}")


if __name__ == "__main__":
    main()
