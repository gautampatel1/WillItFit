"""Score one reconstructed ARKitScenes clip against Apple's depth-sensor ground truth.

Aligns our camera path to the true camera path (rotation, translation, one scale).
That scale is the true size correction, which we compare with the automatic one.
Then measures how far our 3D points are from the true surface.

    python -m willitfit.recon.eval_arkit <scene_dir>      (needs gt.npz and frame_times.json)
"""
from __future__ import annotations
import json, os, sys
import numpy as np
from scipy.spatial import cKDTree


def umeyama(X, Y):
    """Similarity s, R, t minimising |s R X + t - Y|."""
    mx, my = X.mean(0), Y.mean(0); Xc, Yc = X - mx, Y - my
    U, S, Vt = np.linalg.svd(Yc.T @ Xc / len(X))
    D = np.eye(3); D[2, 2] = np.sign(np.linalg.det(U) * np.linalg.det(Vt))
    R = U @ D @ Vt; s = np.trace(np.diag(S) @ D) / (Xc ** 2).sum(1).mean()
    return s, R, my - s * R @ mx


def evaluate(scene_dir):
    S = np.load(os.path.join(scene_dir, "scene.npz"), allow_pickle=True)
    G = np.load(os.path.join(scene_dir, "gt.npz"))
    times = np.array(json.load(open(os.path.join(scene_dir, "frame_times.json"))))
    traj = G["traj"]; t0 = traj[0, 0]
    gt_c = np.stack([np.interp(t0 + times, traj[:, 0], traj[:, 4 + k]) for k in range(3)], 1) * 100.0   # cm
    ours_c = S["poses"][:, :3, 3].astype(np.float64)
    # the .traj stores world-to-camera; camera centre = -R^T t.  Try both conventions, keep the better fit.
    from scipy.spatial.transform import Rotation as Rot
    rv = np.stack([np.interp(t0 + times, traj[:, 0], traj[:, 1 + k]) for k in range(3)], 1)
    Rw = Rot.from_rotvec(rv).as_matrix()
    gt_c2 = -np.einsum("nji,nj->ni", Rw, gt_c)
    best = None
    for name, g in (("as stored", gt_c), ("inverted", gt_c2)):
        s, R, t = umeyama(ours_c, g); res = np.linalg.norm((s * (R @ ours_c.T).T + t) - g, axis=1)
        if best is None or res.mean() < best[0]: best = (res.mean(), s, R, t, name, np.sqrt((res ** 2).mean()), np.ptp(g, axis=0))
    _, s, R, t, name, rmse, extent = best
    P, V = S["pts3d"], S["valid"]
    pts = P[:, ::3, ::3][V[:, ::3, ::3]].astype(np.float64)
    pts = pts[np.random.default_rng(0).choice(len(pts), min(len(pts), 200_000), replace=False)]
    ours_in_gt = s * (R @ pts.T).T + t
    d, _ = cKDTree(G["mesh"].astype(np.float64) * 100.0).query(ours_in_gt, k=1)
    from .auto_scale import estimate
    au = estimate(scene_dir)
    return dict(true_scale=float(s), auto_scale=au.get("scale"), auto_doors=au.get("n_doors", 0),
                scale_error_raw_pct=float((1 / s - 1) * 100), camera_path_rmse_cm=float(rmse), pose_convention=name,
                camera_path_extent_cm=[float(x) for x in extent],
                surface_error_median_cm=float(np.median(d)), surface_error_p90_cm=float(np.percentile(d, 90)),
                auto_scale_error_pct=float((au["scale"] / s - 1) * 100) if au.get("scale") else None)


if __name__ == "__main__":
    r = evaluate(sys.argv[1]); print(json.dumps(r, indent=1))
