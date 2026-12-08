"""Turn a walk filmed in the WillItFit phone app into a scene the fit check can use. No graphics card and no
reconstruction model: the phone recorded, for every frame, the picture, the exact lens, where it was (metres) and,
on phones with a depth sensor, the measured depth. The 3D points come straight from those.

    python -m willitfit.recon.capture_scene data/captures/cap_...      -> writes scene.npz and capture.json there

Capture format "willitfit-capture-1": meta.json, frames/NNNNNN.jpg, depth/NNNNNN.f32 (metres), depth/NNNNNN.conf (0,1,2).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

GRID = 2                 # the depth map (256 x 192) is enlarged this many times, and the picture shrunk to match
MAX_DEPTH_M = 5.0        # the depth sensor is not trusted beyond this
MIN_CONF = 1             # 0 = unsure, 1 = fair, 2 = sure

# quarter turns that make the picture upright, and how the camera's axes turn with it (new camera -> old camera)
_TURN = {0: np.eye(3), 1: np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1.0]]), 2: np.diag([-1, -1, 1.0]), 3: np.array([[0, 1, 0], [-1, 0, 0], [0, 0, 1.0]])}


def quarter_turns(pose_arkit):
    """np.rot90 count that makes the picture upright. ARKit camera: x along the picture's width, y up the picture, z towards the viewer; world y is up."""
    up = pose_arkit[:3, :3].T @ np.array([0, 1.0, 0])
    if abs(up[1]) >= abs(up[0]): return 0 if up[1] > 0 else 2
    return 1 if up[0] > 0 else 3


def upright(img, K, T_cv, k):
    """Turn picture, lens matrix and camera pose together by k quarter turns (np.rot90 convention, counter-clockwise)."""
    H, W = img.shape[:2]; fx, fy, cx, cy = K[0, 0], K[1, 1], K[0, 2], K[1, 2]
    if k == 0: K2 = K.copy()
    elif k == 1: K2 = np.array([[fy, 0, cy], [0, fx, W - 1 - cx], [0, 0, 1.0]])
    elif k == 2: K2 = np.array([[fx, 0, W - 1 - cx], [0, fy, H - 1 - cy], [0, 0, 1.0]])
    else: K2 = np.array([[fy, 0, H - 1 - cy], [0, fx, cx], [0, 0, 1.0]])
    T2 = T_cv.copy(); T2[:3, :3] = T_cv[:3, :3] @ _TURN[k]
    return np.ascontiguousarray(np.rot90(img, k)), K2, T2


def build(capture_dir):
    d = Path(capture_dir); meta = json.loads((d / "meta.json").read_text()); F = meta["frames"]
    if not meta.get("has_depth") or not F or "depth_file" not in F[0]: raise ValueError("this walk has no depth; phones without a depth sensor are not handled yet")
    k = quarter_turns(np.array(F[len(F) // 2]["pose"], float).reshape(4, 4)); flip = np.diag([1, -1, -1, 1.0])
    pts, val, imgs, Ks, Ts, names, conf_all = [], [], [], [], [], [], []
    for f in F:
        dw, dh = f["depth_size"]; depth = np.fromfile(d / f["depth_file"], np.float32).reshape(dh, dw)
        conf = np.fromfile(d / f["confidence_file"], np.uint8).reshape(dh, dw) if "confidence_file" in f else np.full((dh, dw), 2, np.uint8)
        W, H = dw * GRID, dh * GRID; img = cv2.imread(str(d / f["file"]))
        if img is None: continue
        iw, ih = f["image_size"]; img = cv2.cvtColor(cv2.resize(img, (W, H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        depth = cv2.resize(depth, (W, H), interpolation=cv2.INTER_LINEAR); conf = cv2.resize(conf, (W, H), interpolation=cv2.INTER_NEAREST)
        K = np.array(f["intrinsics"], float).reshape(3, 3); K[0] *= W / iw; K[1] *= H / ih
        T = np.array(f["pose"], float).reshape(4, 4) @ flip                              # ARKit camera axes -> the usual computer-vision ones (x right, y down, z forward)
        u, v = np.meshgrid(np.arange(W, dtype=np.float64), np.arange(H, dtype=np.float64))
        cam = np.stack([(u - K[0, 2]) / K[0, 0] * depth, (v - K[1, 2]) / K[1, 1] * depth, depth], -1)
        world = cam @ T[:3, :3].T + T[:3, 3]; ok = (conf >= MIN_CONF) & (depth > 0.2) & (depth < MAX_DEPTH_M) & np.isfinite(depth)
        # depth edges smear when enlarged: drop pixels where depth jumps
        gx = np.abs(np.diff(depth, axis=1, prepend=depth[:, :1])); gy = np.abs(np.diff(depth, axis=0, prepend=depth[:1])); ok &= (gx < 0.06 * depth) & (gy < 0.06 * depth)
        img2, K2, T2 = upright(img, K, T, k)
        pts.append(np.rot90(world, k) * 100.0); val.append(np.rot90(ok, k)); conf_all.append(np.rot90(conf, k)); imgs.append(img2); Ks.append(K2); T2[:3, 3] *= 100.0; Ts.append(T2); names.append(Path(f["file"]).name)
    out = dict(pts3d=np.stack(pts).astype(np.float32), valid=np.stack(val), conf=np.stack(conf_all).astype(np.float16), images=np.stack(imgs), intrinsics=np.stack(Ks).astype(np.float32),
               poses=np.stack(Ts).astype(np.float32), names=np.array(names), metric_scaling_factor=np.ones(len(names), np.float32))
    np.savez_compressed(d / "scene.npz", **out)
    P = out["poses"][:, :3, 3]; info = {"source": "phone app", "device": meta.get("device"), "system": meta.get("system"), "frames": len(names), "quarter_turns": int(k), "grid": [int(out["images"].shape[2]), int(out["images"].shape[1])],
                                        "walked_m": round(float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum()) / 100, 2), "seconds": round(F[-1]["time"] - F[0]["time"], 1),
                                        "valid_share_pct": round(float(out["valid"].mean()) * 100, 1), "product": meta.get("product")}
    (d / "capture.json").write_text(json.dumps(info, indent=1)); return info


if __name__ == "__main__":
    print(json.dumps(build(sys.argv[1]), indent=1))
