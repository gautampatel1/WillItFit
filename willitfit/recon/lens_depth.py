"""Correct a reconstruction for a wrongly guessed lens, using the true lens (from the video file or the recording app).

What we measured on 21 depth recordings (7 Dec): when the model believes a wider lens than the real one, sizes ACROSS
the view stay right but every distance AWAY from the camera is shortened by (believed lens / true lens).
So: stretch each frame's depth by g = true / believed, and stretch the forward part of each camera step by the same g.
Nothing is re-run on the graphics card.

    correct(scene_npz, out_npz, true_fraction)       true_fraction = focal length in pixels / short side of the frame
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

LIMIT = (0.6, 1.7)       # a correction outside this is not believable; leave the scene alone


def factors(intrinsics, short, true_fraction):
    fx = intrinsics[:, 0, 0].astype(np.float64) / short; g = true_fraction / fx
    if fx.std() / fx.mean() < 0.08: g = np.full_like(g, np.median(g))            # steady lens: one factor for the whole scene
    return g


def new_poses(T, g):
    """Stretch the forward part of every step between neighbouring cameras by g (sideways and up-down parts are kept)."""
    T2 = T.astype(np.float64).copy()
    for i in range(1, len(T)):
        d = T[i, :3, 3].astype(np.float64) - T[i - 1, :3, 3]; fwd = T[i - 1, :3, 2].astype(np.float64); gi = 0.5 * (g[i] + g[i - 1])
        T2[i, :3, 3] = T2[i - 1, :3, 3] + d + (gi - 1.0) * float(d @ fwd) * fwd
    return T2


def correct(scene_npz, out_npz, true_fraction):
    z = np.load(scene_npz, allow_pickle=True); d = {k: z[k] for k in z.files}; short = min(d["images"].shape[1:3]); g = factors(d["intrinsics"], short, true_fraction)
    info = {"factor_median": round(float(np.median(g)), 3), "factor_range": [round(float(g.min()), 3), round(float(g.max()), 3)], "changed": False}
    if abs(np.median(g) - 1) < 0.03 or not (LIMIT[0] < g.min() and g.max() < LIMIT[1]): return info
    T = d["poses"]; T2 = new_poses(T, g); P = d["pts3d"].astype(np.float32); K = d["intrinsics"].copy()
    for i in range(len(P)):
        R = T[i, :3, :3].astype(np.float32); c = (P[i] - T[i, :3, 3].astype(np.float32)) @ R; c[..., 2] *= np.float32(g[i]); P[i] = c @ R.T + T2[i, :3, 3].astype(np.float32)
        K[i, 0, 0] *= g[i]; K[i, 1, 1] *= g[i]
    d["pts3d"] = P; d["poses"] = T2.astype(T.dtype); d["intrinsics"] = K; d["valid"] = d["valid"] & np.all(np.isfinite(P), axis=-1)
    Path(out_npz).parent.mkdir(parents=True, exist_ok=True); np.savez_compressed(out_npz, **d); info["changed"] = True; return info
