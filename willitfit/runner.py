"""Run every product through a measured path and write verdicts for the failure study.

A path spec (JSON) lists segments in walking order; each segment refers to pinch-point
measurements by "<pinch_id>.<measure>", e.g. "P2.clear_width". Values come from either
  * tape:   benchmark/pinch_points.csv (mean of the two readings; sd from their spread,
            floored at 0.3 cm), or
  * a reconstruction: <scene folder>/measurements.csv from willitfit.recon.measure_scene
            (value and sd as estimated from the video or LiDAR capture).

Example spec (benchmark/paths/EXAMPLE.json):
{
  "path_id": "H01",
  "segments": [
    {"type": "doorway", "name": "front door", "clear_width": "P1.clear_width",
     "frame_height": "P1.frame_height"},
    {"type": "turn", "name": "hall into bedroom", "arm_in": "P2.arm_width",
     "arm_out": "P3.clear_width", "clear_height": "P3.frame_height"}
  ]
}

Usage:
  python -m willitfit.runner benchmark/paths/H01.json --source tape
  python -m willitfit.runner benchmark/paths/H01.json --source data/H01/video/measurements.csv
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path as FsPath

import numpy as np

from . import baselines
from .geometry import Box, Doorway, HallwayTurn, Measurement, Path
from .uncertainty import clearance_margin, probability_of_fit

TAPE_SD_FLOOR = 0.3
ROOT = FsPath(__file__).resolve().parent.parent


def load_tape(path_id: str, csv_path=ROOT / "benchmark" / "pinch_points.csv"):
    out = {}
    for r in csv.DictReader(open(csv_path)):
        if r["path_id"] != path_id:
            continue
        vals = [float(v) for v in (r["value_cm_reading1"], r["value_cm_reading2"],
                                   r.get("value_cm_reading3") or "") if v and v.strip()]
        if not vals:
            continue
        sd = max(TAPE_SD_FLOOR, float(np.std(vals, ddof=1))) if len(vals) >= 2 else TAPE_SD_FLOOR
        if (r.get("sd_cm") or "").strip():  # stated uncertainty, e.g. coarse tape or assumed value
            sd = max(sd, float(r["sd_cm"]))
        out[f"{r['pinch_id']}.{r['measure']}"] = (float(np.mean(vals)), sd)
    return out


def load_recon(csv_path):
    return {f"{r['pinch_id']}.{r['measure']}": (float(r["value_cm"]), float(r["sd_cm"]))
            for r in csv.DictReader(open(csv_path))}


def build_path(spec: dict, values: dict) -> Path:
    def m(ref):
        if ref not in values:
            raise KeyError(f"Path {spec['path_id']}: no measurement for '{ref}'")
        mean, sd = values[ref]
        return Measurement(mean, sd, ref)

    segs = []
    for s in spec["segments"]:
        if s["type"] == "doorway":
            if "clear_width" in s:  # measured with the door as it will be during delivery
                segs.append(Doorway(m(s["clear_width"]), m(s["frame_height"]), slab_thickness=0.0,
                                    stop_depth=0.0, door_removed=True, name=s["name"]))
            else:
                segs.append(Doorway(m(s["frame_width"]), m(s["frame_height"]),
                                    door_removed=s.get("door_removed", False), name=s["name"]))
        elif s["type"] == "turn":
            segs.append(HallwayTurn(m(s["arm_in"]), m(s["arm_out"]), m(s["clear_height"]),
                                    name=s["name"], into_room=bool(s.get("into_room", False)),
                                    jamb_depth=float(s.get("jamb_depth", 11.5))))
        elif s["type"] == "stairs":
            from .stairs import StairFlight
            opt = lambda k, default: m(s[k]) if k in s else default  # noqa: E731
            segs.append(StairFlight(int(s["n_risers"]), m(s["riser"]), m(s["tread"]), m(s["headroom"]),
                                    m(s["clear_width"]), opt("ceiling_bottom", 244.0),
                                    opt("ceiling_top", 244.0), kind=s.get("kind", "open"),
                                    name=s["name"]))
        else:
            raise ValueError(f"Unknown segment type {s['type']}")
    return Path(segs, name=spec["path_id"])


def load_products(csv_path=ROOT / "benchmark" / "products.csv", listing_sd=0.7, profiles=True):
    """Products as boxes, or as calibrated side profiles when the listing gives diagonal
    depth, arm height and inside seat depth (legs assumed removed when detachable)."""
    from .profile import ProfileBox

    prods = []
    for r in csv.DictReader(open(csv_path)):
        pid = r["product_id"]
        diag = float(r["diagonal_depth_cm"]) if r.get("diagonal_depth_cm") else None
        f = lambda k: float(r[k]) if r.get(k) else None  # noqa: E731
        if profiles and diag and f("arm_height_cm") and f("seat_depth_cm"):
            obj = ProfileBox.from_listing(f("length_cm"), f("depth_cm"), f("height_cm"),
                                          f("arm_height_cm"), f("seat_depth_cm"), diag,
                                          f("leg_height_cm") or 0.0,
                                          legs_removed="legs" in r.get("detachable_parts", ""),
                                          name=pid, sd=listing_sd,
                                          hook_min_width=f("hook_min_width_cm"))
        else:
            obj = Box(Measurement(float(r["length_cm"]), listing_sd, f"{pid}.length"),
                      Measurement(float(r["depth_cm"]), listing_sd, f"{pid}.depth"),
                      Measurement(float(r["height_cm"]), listing_sd, f"{pid}.height"), name=pid)
        prods.append((r, obj, diag))
    return prods


def run(spec_file: str, source: str, out_csv: str | None = None, n: int = 20000):
    spec = json.loads(FsPath(spec_file).read_text())
    values = load_tape(spec["path_id"]) if source == "tape" else load_recon(source)
    path = build_path(spec, values)
    method = "tape" if source == "tape" else FsPath(source).parent.name
    rows = []
    print(f"Path {spec['path_id']} ({method}):")
    print(f"  {'product':<36}{'rule':>6}{'exact':>7}{'margin cm':>11}{'P(fit)':>8}  tightest")
    for r, box, diag in load_products():
        rule = baselines.rule_of_thumb(path, box, diag)
        det = baselines.deterministic(path, box)
        # Path margin = smallest segment margin (fitting is an AND over segments, monotone
        # in inflation). Planner-backed segments report theirs from the probability step.
        slow_info = {}
        pr = probability_of_fit(path, box, n=n, slow_info=slow_info)
        fast = [sg for sg in path.segments if not getattr(sg, "slow", False)]
        margins = [info["margin"] for info in slow_info.values()]
        if fast:
            margins.append(clearance_margin(Path(fast), box))
        margin = min(margins)
        seg_p = {k[2:-1]: v for k, v in pr.items() if k != "P(fit)"}
        tight = min(seg_p, key=seg_p.get)
        rows.append({"path_id": spec["path_id"], "method": method, "product_id": r["product_id"],
                     "rule_of_thumb": int(rule), "deterministic": int(det),
                     "margin_cm": round(margin, 2), "p_fit": round(pr["P(fit)"], 4),
                     "tightest_segment": tight})
        print(f"  {r['product_id'] + ' ' + r['product_name']:<36.36}{'fit' if rule else 'no':>6}"
              f"{'fit' if det else 'no':>7}{margin:>+11.1f}{pr['P(fit)']:>8.2f}  {tight}")
    out = FsPath(out_csv or ROOT / "benchmark" / "results" / f"{spec['path_id']}_{method}.csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"-> {out}")
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("spec")
    ap.add_argument("--source", default="tape", help="'tape' or a reconstruction measurements.csv")
    ap.add_argument("--out")
    a = ap.parse_args()
    run(a.spec, a.source, a.out)


if __name__ == "__main__":
    main()
