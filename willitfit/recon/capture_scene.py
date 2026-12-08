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

VERSION = 3              # raise whenever the settings or method below change, so saved scenes are rebuilt
GRID = 2                 # the depth map (256 x 192) is enlarged this many times, and the picture shrunk to match
MAX_DEPTH_M = 2.2        # depth from further away than this smears into doorways (tested on two walks through the same door, 8 Dec)
CARVE = True             # remove points that other frames looked straight through: a door leaf pushed open during the walk, and far-range smear
SEE_THROUGH_M = 4.5      # but out to here it can still show that a spot is empty
CENTRE = 1.0             # share of the picture, around its middle, whose depth is used (1.0 = all of it)
MIN_CONF = 2             # 0 = unsure, 1 = fair, 2 = sure
EDGE_JUMP = 0.04         # a step in depth of more than this share between neighbouring sensor pixels is an edge
EDGE_MARGIN = 2          # sensor pixels dropped either side of an edge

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


def carve(pts, val, own, sees, Ks, Ts, far_m=1.3, votes=2, step=2, cell_m=0.025):
    """Remove points that later or earlier frames looked straight through. Depth measured from far away is noisy and
    smears into doorways, and a door leaf pushed open during the walk is recorded at every angle it passed through;
    a frame that sees a surface BEHIND such a point proves the point is not there (any more).
    Only points measured from further than far_m are questioned. They are grouped into 2.5 cm cells first, so each
    spot is tested once, not once per pixel. Returns the share of points removed, in percent."""
    N = len(pts); H, W = val[0].shape; before = sum(int(v.sum()) for v in val); gone = 0
    idx = [np.nonzero(val[i] & (own[i] > far_m)) for i in range(N)]
    X = np.concatenate([pts[i][idx[i]] for i in range(N)]).astype(np.float32); src = np.concatenate([np.full(len(idx[i][0]), i, np.int32) for i in range(N)])
    if len(X) == 0: return 0.0
    q = np.floor(X / cell_m).astype(np.int64); q -= q.min(0); span = q.max(0) + 1
    key = (q[:, 0] * span[1] + q[:, 1]) * span[2] + q[:, 2]
    uk, inv = np.unique(key, return_inverse=True); n = len(uk)
    cnt = np.bincount(inv, minlength=n).astype(np.float32); C = np.stack([np.bincount(inv, X[:, a], n) for a in range(3)], 1).astype(np.float32) / cnt[:, None]
    first = np.full(n, N, np.int32); last = np.full(n, -1, np.int32); np.minimum.at(first, inv, src); np.maximum.at(last, inv, src)
    hits = np.zeros(n, np.uint8)
    for j in range(0, N, step):
        R = Ts[j][:3, :3].astype(np.float32); t = Ts[j][:3, 3].astype(np.float32); K = Ks[j]
        cand = np.nonzero((j < first - 3) | (j > last + 3))[0]          # frames that recorded the spot themselves do not vote on it
        if len(cand) == 0: continue
        c = (C[cand] - t) @ R; z = c[:, 2]; front = z > 0.3; cand = cand[front]; c = c[front]; z = z[front]
        u = np.round(K[0, 0] * c[:, 0] / z + K[0, 2]).astype(np.int32); v = np.round(K[1, 1] * c[:, 1] / z + K[1, 2]).astype(np.int32)
        inside = (u >= 0) & (u < W) & (v >= 0) & (v < H); cand = cand[inside]; u = u[inside]; v = v[inside]; z = z[inside]
        d = own[j][v, u]; ok = sees[j][v, u]
        hits[cand[ok & (z < d - np.maximum(0.10, 0.06 * d))]] += 1          # this frame saw a surface clearly further away along the same line of sight
    kill = (hits >= votes)[inv]; pos = 0
    for i in range(N):
        m = len(idx[i][0]); kk = kill[pos:pos + m]; pos += m
        if kk.any(): val[i][idx[i][0][kk], idx[i][1][kk]] = False; gone += int(kk.sum())
    return round(gone / max(1, before) * 100, 1)


def build(capture_dir, reuse=False):
    d = Path(capture_dir)
    if reuse and (d / "scene.npz").exists() and (d / "capture.json").exists():          # the same walk checked for another item: the scene has not changed
        info = json.loads((d / "capture.json").read_text())
        if info.get("builder") == VERSION: return info
    meta = json.loads((d / "meta.json").read_text()); F = meta["frames"]
    if not meta.get("has_depth") or not F or "depth_file" not in F[0]: raise ValueError("this walk has no depth; phones without a depth sensor are not handled yet")
    k = quarter_turns(np.array(F[len(F) // 2]["pose"], float).reshape(4, 4)); flip = np.diag([1, -1, -1, 1.0])
    pts, val, imgs, Ks, Ts, names, conf_all, own, sees = [], [], [], [], [], [], [], [], []
    for f in F:
        dw, dh = f["depth_size"]; depth = np.fromfile(d / f["depth_file"], np.float32).reshape(dh, dw)
        conf = np.fromfile(d / f["confidence_file"], np.uint8).reshape(dh, dw) if "confidence_file" in f else np.full((dh, dw), 2, np.uint8)
        W, H = dw * GRID, dh * GRID; img = cv2.imread(str(d / f["file"]))
        if img is None: continue
        iw, ih = f["image_size"]; img = cv2.cvtColor(cv2.resize(img, (W, H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        # at the edge of a door frame the sensor blends near and far depth into points that float in the opening:
        # find depth jumps at the sensor's own resolution and drop a margin around them
        jump = np.zeros(depth.shape, np.uint8); r = EDGE_JUMP
        jump[:, 1:] |= (np.abs(np.diff(depth, axis=1)) > r * np.minimum(depth[:, 1:], depth[:, :-1])).astype(np.uint8); jump[1:, :] |= (np.abs(np.diff(depth, axis=0)) > r * np.minimum(depth[1:, :], depth[:-1, :])).astype(np.uint8)
        edge = cv2.dilate(jump, np.ones((2 * EDGE_MARGIN + 1, 2 * EDGE_MARGIN + 1), np.uint8)) > 0
        depth = cv2.resize(depth, (W, H), interpolation=cv2.INTER_LINEAR); conf = cv2.resize(conf, (W, H), interpolation=cv2.INTER_NEAREST); edge = cv2.resize(edge.astype(np.uint8), (W, H), interpolation=cv2.INTER_NEAREST) > 0
        K = np.array(f["intrinsics"], float).reshape(3, 3); K[0] *= W / iw; K[1] *= H / ih
        T = np.array(f["pose"], float).reshape(4, 4) @ flip                              # ARKit camera axes -> the usual computer-vision ones (x right, y down, z forward)
        u, v = np.meshgrid(np.arange(W, dtype=np.float64), np.arange(H, dtype=np.float64))
        cam = np.stack([(u - K[0, 2]) / K[0, 0] * depth, (v - K[1, 2]) / K[1, 1] * depth, depth], -1)
        world = cam @ T[:3, :3].T + T[:3, 3]; ok = (conf >= MIN_CONF) & (depth > 0.2) & (depth < MAX_DEPTH_M) & np.isfinite(depth)
        # depth edges smear when enlarged: drop pixels where depth jumps
        ok &= ~edge
        if CENTRE < 1.0: ok &= (np.abs(u - (W - 1) / 2) <= CENTRE * W / 2) & (np.abs(v - (H - 1) / 2) <= CENTRE * H / 2)
        img2, K2, T2 = upright(img, K, T, k)
        see = (conf >= 1) & (depth > 0.2) & (depth < SEE_THROUGH_M) & np.isfinite(depth) & ~edge          # where this frame's depth can show that a spot is empty
        own.append(np.rot90(depth, k).astype(np.float32)); sees.append(np.rot90(see, k))
        pts.append(np.rot90(world, k).astype(np.float32)); val.append(np.rot90(ok, k).copy()); conf_all.append(np.rot90(conf, k)); imgs.append(img2); Ks.append(K2); Ts.append(T2); names.append(Path(f["file"]).name)
    removed = carve(pts, val, own, sees, Ks, Ts) if CARVE else 0.0
    pts = [p * 100.0 for p in pts]
    for T2 in Ts: T2[:3, 3] *= 100.0
    out = dict(pts3d=np.stack(pts).astype(np.float32), valid=np.stack(val), see=np.stack(sees), conf=np.stack(conf_all).astype(np.float16), images=np.stack(imgs), intrinsics=np.stack(Ks).astype(np.float32),
               poses=np.stack(Ts).astype(np.float32), names=np.array(names), metric_scaling_factor=np.ones(len(names), np.float32))
    np.savez_compressed(d / "scene.npz", **out)
    P = out["poses"][:, :3, 3]; info = {"source": "phone app", "builder": VERSION, "device": meta.get("device"), "system": meta.get("system"), "frames": len(names), "quarter_turns": int(k), "grid": [int(out["images"].shape[2]), int(out["images"].shape[1])],
                                        "walked_m": round(float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum()) / 100, 2), "seconds": round(F[-1]["time"] - F[0]["time"], 1),
                                        "valid_share_pct": round(float(out["valid"].mean()) * 100, 1), "carved_share_pct": removed, "product": meta.get("product")}
    (d / "capture.json").write_text(json.dumps(info, indent=1)); return info


if __name__ == "__main__":
    print(json.dumps(build(sys.argv[1]), indent=1))
