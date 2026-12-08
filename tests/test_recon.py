"""End-to-end check of the measurement front end on a synthetic doorway.

We ray-cast a doorway (two jambs 80 cm apart, back wall with an ArUco marker) from two
camera positions, add 0.3 cm noise and a 3% scale error (as a reconstruction might),
then run the real scale-check and measurement code and compare to the truth.
"""

import json

import cv2
import numpy as np
import pytest

from willitfit.recon.aruco_scale import DICT, scale_from_scene
from willitfit.recon.measure import combine_views, fit_plane, measure_gap
from willitfit.recon.measure_scene import measure_scene

TRUE_WIDTH, MARKER_CM, SCALE_ERR = 80.0, 20.0, 0.97
W, H, F = 1280, 960, 900.0


def render(cam_x, rng):
    u, v = np.meshgrid(np.arange(W), np.arange(H))
    d = np.stack([(u - W / 2) / F, (v - H / 2) / F, np.ones_like(u, float)], -1)
    o = np.array([cam_x, 0.0, 0.0])
    t = np.full((H, W), np.inf)
    label = np.zeros((H, W), np.uint8)  # 0 wall, 1 left jamb, 2 right jamb
    t_wall = (300 - o[2]) / d[..., 2]
    t, label = t_wall.copy(), label
    for lab, xj in ((1, -TRUE_WIDTH / 2), (2, TRUE_WIDTH / 2)):
        with np.errstate(divide="ignore", invalid="ignore"):
            tj = (xj - o[0]) / d[..., 0]
        z = o[2] + tj * d[..., 2]
        hit = (tj > 0) & (z >= 150) & (z <= 300) & (tj < t)
        t[hit], label[hit] = tj[hit], lab
    P = o + t[..., None] * d
    img = np.full((H, W, 3), 170, np.uint8)
    img[label == 1], img[label == 2] = (200, 80, 80), (80, 80, 200)
    # Marker on the back wall, centred at x=0, y=0.
    mk = cv2.aruco.generateImageMarker(cv2.aruco.getPredefinedDictionary(DICT), 0, 200)
    wall = label == 0
    mx, my = (P[..., 0] + MARKER_CM / 2) / MARKER_CM, (P[..., 1] + MARKER_CM / 2) / MARKER_CM
    inside = wall & (mx >= 0) & (mx < 1) & (my >= 0) & (my < 1)
    pad = 1.4  # white quiet zone around the marker
    qx, qy = (P[..., 0] + pad * MARKER_CM / 2), (P[..., 1] + pad * MARKER_CM / 2)
    quiet = wall & (qx >= 0) & (qx < pad * MARKER_CM) & (qy >= 0) & (qy < pad * MARKER_CM)
    img[quiet] = 255
    vals = mk[(my[inside] * 200).astype(int), (mx[inside] * 200).astype(int)]
    img[inside] = vals[:, None]
    pts = (P * SCALE_ERR + rng.normal(0, 0.3, P.shape)).astype(np.float32)
    return pts, img, label


def hull(mask):
    ys, xs = np.nonzero(mask)
    pts = np.stack([xs, ys], 1).astype(np.int32)
    return cv2.convexHull(pts).reshape(-1, 2).tolist()


@pytest.fixture(scope="module")
def scene(tmp_path_factory):
    rng = np.random.default_rng(0)
    d = tmp_path_factory.mktemp("scene")
    pts, imgs, anns = [], [], []
    for v, cx in enumerate((-8.0, 0.0, 9.0)):
        p, img, lab = render(cx, rng)
        pts.append(p)
        imgs.append(img)
        # Outline jambs a little inside their true extent, as a careful annotator would.
        er = lambda m: cv2.erode(m.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0  # noqa: E731
        anns.append({"pinch_id": "P1", "measure": "clear_width", "view": v,
                     "poly_a": hull(er(lab == 1)), "poly_b": hull(er(lab == 2))})
    np.savez_compressed(d / "scene.npz", pts3d=np.stack(pts), images=np.stack(imgs),
                        valid=np.ones((3, H, W), bool))
    (d / "annotations.json").write_text(json.dumps(anns))
    return d / "scene.npz"


def test_plane_fit_recovers_normal():
    rng = np.random.default_rng(3)
    pts = np.c_[np.full(500, 12.0), rng.uniform(0, 100, 500), rng.uniform(0, 100, 500)]
    pts += rng.normal(0, 0.2, pts.shape)
    pl = fit_plane(pts)
    assert abs(abs(pl.normal[0]) - 1) < 1e-3 and pl.inlier_rms < 0.3


def test_gap_and_combination():
    rng = np.random.default_rng(4)
    ests = []
    for _ in range(3):
        a = np.c_[rng.normal(0, 0.3, 400), rng.uniform(0, 200, 400), rng.uniform(0, 15, 400)]
        b = np.c_[rng.normal(76.0, 0.3, 400), rng.uniform(0, 200, 400), rng.uniform(0, 15, 400)]
        ests.append(measure_gap(a, b, n_boot=60))
    c = combine_views(ests)
    assert c.mean_cm == pytest.approx(76.0, abs=0.3) and not c.sd_is_lower_bound


def test_marker_scale_and_width_end_to_end(scene):
    sc = scale_from_scene(str(scene), MARKER_CM)
    assert sc["n"] >= 2, sc
    assert sc["scale"] == pytest.approx(1 / SCALE_ERR, rel=0.01)
    scene.with_name("scale.json").write_text(json.dumps(sc))
    rows = measure_scene(str(scene), "SYN01", "synthetic")
    assert len(rows) == 1
    r = rows[0]
    assert r["value_cm"] == pytest.approx(TRUE_WIDTH, abs=1.0)
    assert abs(r["value_cm"] - TRUE_WIDTH) < 3 * max(r["sd_cm"], 0.2)
