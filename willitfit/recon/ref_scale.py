"""Scale check from a tape-measured reference when no ArUco marker is in the video.

Uses one annotated measurement whose true size is known from tape (a door's frame height
is ideal: tall, flat, measured to the centimetre) as the scale bar. Writes scale.json in
the same format as aruco_scale.py, so measure_scene.py applies it to everything else.
The reference measurement itself must then be left out of the error statistics.

Usage (after annotate, before measure_scene):
    python -m willitfit.recon.ref_scale SCENE.npz --ref P1.frame_height --true-cm 203.2
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from .measure import measure_gap, points_in_polygon


def scale_from_reference(scene_npz: str, ref: str, true_cm: float) -> dict:
    scene = Path(scene_npz)
    s = np.load(scene, allow_pickle=True)
    pid, meas = ref.split(".", 1)
    ann = [a for a in json.loads(scene.with_name("annotations.json").read_text())
           if a["pinch_id"] == pid and a["measure"] == meas]
    if not ann:
        raise SystemExit(f"No annotation for {ref}; outline it in annotate first.")
    vals = []
    for a in ann:
        v = a["view"]
        pa = points_in_polygon(s["pts3d"][v], s["valid"][v], a["poly_a"])
        pb = points_in_polygon(s["pts3d"][v], s["valid"][v], a["poly_b"])
        vals.append(measure_gap(pa, pb, n_boot=50).value_cm)
    ratios = true_cm / np.array(vals)
    return {"scale": float(np.median(ratios)),
            "scale_sd": float(np.std(ratios, ddof=1)) if len(ratios) > 1 else None,
            "n": len(ratios), "source": f"reference {ref} = {true_cm} cm (tape)",
            "note": f"exclude {ref} from error statistics"}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene")
    ap.add_argument("--ref", required=True, help="pinch_id.measure, e.g. P1.frame_height")
    ap.add_argument("--true-cm", type=float, required=True)
    a = ap.parse_args()
    res = scale_from_reference(a.scene, a.ref, a.true_cm)
    out = Path(a.scene).with_name("scale.json")
    out.write_text(json.dumps(res, indent=2))
    sd = res["scale_sd"]
    print(f"scale = {res['scale']:.4f}" + (f" +/- {sd:.4f}" if sd else "") + f" from {res['n']} views -> {out}")


if __name__ == "__main__":
    main()
