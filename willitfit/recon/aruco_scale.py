"""Scale check with a printed ArUco marker of known size.

MapAnything predicts metric geometry, but a few percent of scale error is 2 to 3 cm on a
door. Tape a printed marker flat near each pinch point; every view that sees it gives an
independent scale estimate (true edge / reconstructed edge). We report the median ratio
and its spread, and apply them in `measure_scene.py`. The spread is also direct evidence
of reconstruction error for the paper.

Usage:
    python -m willitfit.recon.aruco_scale SCENE.npz --marker-cm 18.0
    python -m willitfit.recon.aruco_scale --make-marker marker.png --marker-cm 18.0
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

DICT = cv2.aruco.DICT_4X4_50


def make_marker(path: str, marker_cm: float = 18.0, marker_id: int = 0, dpi: int = 300):
    """Write a printable marker PNG at true size for `dpi` (print at 100%, no scaling)."""
    px = int(round(marker_cm / 2.54 * dpi))
    border = int(round(0.6 / 2.54 * dpi))
    img = cv2.aruco.generateImageMarker(cv2.aruco.getPredefinedDictionary(DICT), marker_id, px)
    page = np.full((px + 2 * border + 120, px + 2 * border), 255, np.uint8)
    page[border:border + px, border:border + px] = img
    cv2.putText(page, f"WillItFit ArUco 4x4 id={marker_id}  black square = {marker_cm:.1f} cm "
                f"(measure after printing)", (border, border + px + 80),
                cv2.FONT_HERSHEY_SIMPLEX, 0.9, 0, 2)
    cv2.imwrite(path, page)
    return path


def _sample(pts3d, valid, x, y, r=4):
    """3D point at sub-pixel (x, y): fit a local plane-like map (x, y) -> XYZ by least
    squares over a (2r+1)^2 window, which averages noise without biasing toward the
    window's centre the way a median would at a corner."""
    h, w = valid.shape
    xi, yi = int(round(x)), int(round(y))
    y0, y1, x0, x1 = max(0, yi - r), min(h, yi + r + 1), max(0, xi - r), min(w, xi + r + 1)
    gy, gx = np.mgrid[y0:y1, x0:x1]
    p, v = pts3d[y0:y1, x0:x1].reshape(-1, 3), valid[y0:y1, x0:x1].ravel()
    if v.sum() < 6:
        return None
    A = np.c_[np.ones(v.sum()), gx.ravel()[v] - x, gy.ravel()[v] - y]
    coef, *_ = np.linalg.lstsq(A, p[v], rcond=None)
    return coef[0]


def scale_from_scene(scene_npz: str, marker_cm: float):
    s = np.load(scene_npz, allow_pickle=True)
    pts3d, valid, images = s["pts3d"], s["valid"], s["images"]
    params = cv2.aruco.DetectorParameters()
    params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    detector = cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(DICT), params)
    ratios, per_view = [], []
    for v in range(len(images)):
        gray = cv2.cvtColor(images[v], cv2.COLOR_RGB2GRAY)
        corners, ids, _ = detector.detectMarkers(gray)
        if ids is None:
            continue
        for c, mid in zip(corners, ids.ravel()):
            P = [_sample(pts3d[v], valid[v], x, y) for x, y in c[0]]
            if any(p is None for p in P):
                continue
            edges = [np.linalg.norm(P[i] - P[(i + 1) % 4]) for i in range(4)]
            measured = float(np.mean(edges))
            ratios.append(marker_cm / measured)
            per_view.append({"view": int(v), "marker_id": int(mid), "edge_cm": measured,
                             "ratio": marker_cm / measured})
    if not ratios:
        return {"scale": 1.0, "scale_sd": None, "n": 0, "note": "no marker found; scale not corrected"}
    r = np.array(ratios)
    return {"scale": float(np.median(r)),
            "scale_sd": float(np.std(r, ddof=1)) if len(r) > 1 else None,
            "n": len(r), "per_view": per_view}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", nargs="?")
    ap.add_argument("--marker-cm", type=float, default=18.0,
                    help="measured edge of the PRINTED black square in cm")
    ap.add_argument("--make-marker", metavar="PNG")
    a = ap.parse_args()
    if a.make_marker:
        print("Wrote", make_marker(a.make_marker, a.marker_cm))
        return
    res = scale_from_scene(a.scene, a.marker_cm)
    out = Path(a.scene).with_name("scale.json")
    out.write_text(json.dumps(res, indent=2))
    sd = res["scale_sd"]
    print(f"scale = {res['scale']:.4f}" + (f" +/- {sd:.4f}" if sd else "") + f" from {res['n']} detections -> {out}")


if __name__ == "__main__":
    main()
