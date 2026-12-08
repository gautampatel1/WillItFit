"""Line a video reconstruction up with the depth-sensor scan of the same place and measure how far apart they are.

For each pair: find the turn, shift and size change that best lays the video's walls on the scan's walls
(coarse search on 5 cm floor-plan grids, then fine fitting point to point), then report
  size_factor     what the video's sizes must be multiplied by to match the scan (1.00 = the app's size was right)
  shape_cm        how far the video's points still are from the scan AFTER the best size is applied (median, 90th percentile)
  asis_cm         the same with the app's own size kept (what the user actually gets)
The alignment is saved (pairs/NAME.json) so per-frame depth labels can be drawn from it later for training.

    python -m willitfit.recon.pair_eval            (all pairs in PAIRS that exist; writes data/eval/pairs.json)
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

PAIRS = [  # name, video scene (under data/), scan, place
    ("room2_IMG9653", "walk1", "lidar/Room2/Room2.glb", "Room 2"), ("room2_IMG9653_second", "walk1/alt", "lidar/Room2/Room2.glb", "Room 2"),
    ("room2_IMG8602", "uploads/walk_8602/sec0", "lidar/Room2/Room2.glb", "Room 2"),
    ("room2_marked", "S02/room2", "lidar/Room2/Room2.glb", "Room 2"), ("room1_marked", "S02/room1", "lidar/Room1/Room1.glb", "Room 1"),
    ("parking_a", "S02/park_a", "lidar/Parking/Parking.glb", "Parking"), ("parking_b", "S02/park_b", "lidar/Parking/Parking.glb", "Parking"), ("parking_c", "S02/park_c", "lidar/Parking/Parking.glb", "Parking"),
    ("parking_p0", "S02r2/p0", "lidar/Parking/Parking.glb", "Parking"), ("parking_p1", "S02r2/p1", "lidar/Parking/Parking.glb", "Parking"),
    ("stairs_a", "S02/stair_a", "lidar/Stairs/Stairs.glb", "Stairs"), ("stairs_b", "S02/stair_b", "lidar/Stairs/Stairs.glb", "Stairs"),
    ("stairs_c", "S02/stair_c", "lidar/Stairs/Stairs.glb", "Stairs"), ("stairs_d", "S02/stair_d", "lidar/Stairs/Stairs.glb", "Stairs"),
]
_scans = {}


def scan_points(path, n=1_200_000):
    if path not in _scans:
        from .scan_map import load_mesh, sample_surface
        V, F = load_mesh(path)[:2]; P = sample_surface(V, F, n=n)[0] * 100.0
        h = P[:, 1]; hist, e = np.histogram(h, bins=np.arange(h.min(), h.max() + 4, 4)); low = e[:-1] < np.percentile(h, 35)
        floor = e[int(np.argmax(np.where(low, hist, 0)))] + 2.0
        _scans[path] = np.stack([P[:, 0], -P[:, 2], h - floor], 1).astype(np.float32)
    return _scans[path]


def _grid(xy, x0, y0, shape, cell):
    g = np.zeros(shape, np.float32); i = ((xy[:, 0] - x0) / cell).astype(int); j = ((xy[:, 1] - y0) / cell).astype(int)
    ok = (i >= 0) & (i < shape[1]) & (j >= 0) & (j < shape[0]); g[j[ok], i[ok]] = 1.0; return g


def from_marks(vid, scan, path, marks):
    """Line-up that starts from the walk the user marked on the scan (start and end), then fine-fits the scan's walls onto the video."""
    from scipy.spatial import cKDTree
    path = np.asarray(path, np.float64); k = max(2, len(path) // 12); vs, ve = path[:k].mean(0), path[-k:].mean(0)
    flip = np.array([1.0, -1.0]); ss, se = np.array(marks["start_cm"]) * flip, np.array(marks["end_cm"]) * flip      # scan axes -> the axes used here
    band = (vid[:, 2] > 40) & (vid[:, 2] < 180); vt = cKDTree(vid[band].astype(np.float64)); rng = np.random.default_rng(0)
    q = scan[(scan[:, 2] > 40) & (scan[:, 2] < 180)].astype(np.float64); q = q[rng.choice(len(q), min(len(q), 60000), replace=False)]; best = None
    for a_, b_ in ((vs, ve), (ve, vs)):                      # the video may have been walked the other way
        dv, ds = b_ - a_, se - ss; th = np.arctan2(ds[1], ds[0]) - np.arctan2(dv[1], dv[0]); s2 = float(np.linalg.norm(ds) / max(1.0, np.linalg.norm(dv)))
        for dth in np.deg2rad([0, -8, 8, -16, 16]):          # two clicks pin the direction only roughly
            R = np.array([[np.cos(th + dth), -np.sin(th + dth)], [np.sin(th + dth), np.cos(th + dth)]]); A = 1.0 * R; b = (ss + se) / 2 - ((a_ + b_) / 2) @ A.T
            for lim, free in ((60, 0), (45, 0), (30, 0), (20, 0), (14, 0), (10, 1), (8, 1), (6, 1), (6, 1)):
                sz = float(np.sqrt(abs(np.linalg.det(A)))); v = np.c_[(q[:, :2] - b) @ np.linalg.inv(A).T, q[:, 2] / sz]; d, idx = vt.query(v, distance_upper_bound=lim); ok = np.isfinite(d)
                if ok.sum() < 800: break
                X, Y = vt.data[idx[ok], :2], q[ok, :2]; mx, my = X.mean(0), Y.mean(0); Xc, Yc = X - mx, Y - my
                U, Sg, Vt = np.linalg.svd(Yc.T @ Xc); D = np.diag([1, np.sign(np.linalg.det(U @ Vt))])
                sn = float(np.clip((Sg * np.diag(D)).sum() / (Xc ** 2).sum(), 0.85, 1.18)) if free else sz
                A = sn * (U @ D @ Vt); b = my - mx @ A.T
            sz = float(np.sqrt(abs(np.linalg.det(A)))); v = np.c_[(q[:, :2] - b) @ np.linalg.inv(A).T, q[:, 2] / sz]; d = vt.query(v, distance_upper_bound=60)[0]; good = float((d < 5).mean())
            if best is None or good > best[0]: best = (good, A.copy(), b.copy(), s2)
    good, A, b, s2 = best
    return {"size": float(np.sqrt(abs(np.linalg.det(A)))), "turn_deg": float(np.degrees(np.arctan2(A[1, 0], A[0, 0]))), "A": A.tolist(), "shift": b.tolist(), "coarse_score": round(good, 3),
            "ceiling_video_cm": None, "ceiling_scan_cm": None, "size_from_two_clicks": round(s2, 3), "from": "marked walk"}


def align(vid, scan, cell=5.0, path=None):
    """vid, scan: (N,3) x, y, height above floor, cm. Returns (size, turn in radians, shift xy), score."""
    import cv2
    from scipy.spatial import cKDTree
    def ceiling(P):          # height of the biggest flat layer above 2 m
        h = P[:, 2][(P[:, 2] > 200) & (P[:, 2] < 420)]
        if len(h) < 500: return None
        hist, e = np.histogram(h, bins=np.arange(200, 422, 2)); return float(e[int(np.argmax(hist))] + 1)
    cv_, cs_ = ceiling(vid), ceiling(scan); s_h = cs_ / cv_ if cv_ and cs_ and 0.7 < cs_ / cv_ < 1.4 else None
    sizes = np.arange(0.86, 1.171, 0.03) if s_h is None else s_h * np.array([0.96, 0.98, 1.0, 1.02, 1.04])      # ceiling height pins the size; the walls then only fine-tune it
    wall = lambda P: P[(P[:, 2] > 40) & (P[:, 2] < 180)][:, :2]
    vw, sw = wall(vid), wall(scan); rng = np.random.default_rng(0)
    vw = vw[rng.choice(len(vw), min(len(vw), 25000), replace=False)]; vc = vw.mean(0); v0 = vw - vc
    r = float(np.linalg.norm(v0, axis=1).max()) * 1.3; x0, y0 = sw.min(0) - r; x1, y1 = sw.max(0) + r
    shape = (int((y1 - y0) / cell) + 1, int((x1 - x0) / cell) + 1); G = cv2.GaussianBlur(_grid(sw, x0, y0, shape, cell), (0, 0), 1.5); FG = np.fft.rfft2(G)
    # floors as well as walls: the floor the video saw must lie on the scan's floor, and the walk itself must stay on it
    flo = lambda P: P[np.abs(P[:, 2]) < 8][:, :2]
    vf = flo(vid); vf = vf[rng.choice(len(vf), min(len(vf), 25000), replace=False)] - vc if len(flo(vid)) > 500 else None
    Gf = cv2.dilate(_grid(flo(scan), x0, y0, shape, cell), np.ones((5, 5), np.uint8)); FGf = np.fft.rfft2(Gf); FGn = np.fft.rfft2(1.0 - Gf)
    pth = None if path is None else np.asarray(path, np.float64) - vc
    cei = lambda P: P[P[:, 2] > 215][:, :2]                                   # ceilings: their outline is the shape of the rooms
    vcl = cei(vid); vcl = vcl[rng.choice(len(vcl), min(len(vcl), 25000), replace=False)] - vc if len(vcl) > 500 else None
    FGc = np.fft.rfft2(cv2.dilate(_grid(cei(scan), x0, y0, shape, cell), np.ones((3, 3), np.uint8))) if len(cei(scan)) > 500 else None
    best = (-1e9, None)
    for s in sizes:
        for th in np.deg2rad(np.arange(0, 360, 3)):
            c, si = np.cos(th), np.sin(th); p = (v0 @ np.array([[c, si], [-si, c]])) * s           # turned and resized, still centred on 0
            g = _grid(p, -r * 1.1, -r * 1.1, shape, cell)                                            # drawn near the grid's corner
            if g.sum() < 50: continue
            corr = np.fft.irfft2(FG * np.conj(np.fft.rfft2(g)), s=shape) / g.sum()
            Rm = np.array([[c, si], [-si, c]])
            if vf is not None:
                gf = _grid((vf @ Rm) * s, -r * 1.1, -r * 1.1, shape, cell); corr = corr + 0.0 * gf.sum()      # the video sees far more floor than a hand-held scan covers, so floor overlap says nothing; kept out
            if vcl is not None and FGc is not None:
                gc = _grid((vcl @ Rm) * s, -r * 1.1, -r * 1.1, shape, cell); corr = corr + np.fft.irfft2(FGc * np.conj(np.fft.rfft2(gc)), s=shape) / max(1.0, gc.sum())
            if pth is not None:
                gp = _grid((pth @ Rm) * s, -r * 1.1, -r * 1.1, shape, cell); corr = corr - 6.0 * np.fft.irfft2(FGn * np.conj(np.fft.rfft2(gp)), s=shape) / max(1.0, gp.sum())
            k = int(np.argmax(corr)); sc = float(corr.flat[k])
            if sc > best[0]:
                dy, dx = np.unravel_index(k, shape); dy = dy - shape[0] if dy > shape[0] // 2 else dy; dx = dx - shape[1] if dx > shape[1] // 2 else dx
                t = np.array([x0 + dx * cell - (-r * 1.1), y0 + dy * cell - (-r * 1.1)]); best = (sc, (float(s), float(th), t - 0))
    score, (s, th, t) = best
    # fine fit: nearest scan wall point for each video wall point, re-solve turn, size and shift, repeat
    tree = cKDTree(sw[rng.choice(len(sw), min(len(sw), 400000), replace=False)]); R = np.array([[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]])
    A = s * R; b = t.copy()
    for lim, free in ((40, 0), (25, 0), (15, 0), (12, 0), (10, 1), (8, 1), (6, 1), (6, 1)):      # size is only re-fitted once the clouds already sit close
        q = v0 @ A.T + b; d, idx = tree.query(q, distance_upper_bound=lim); ok = np.isfinite(d)
        if ok.sum() < 200: break
        X, Y = v0[ok], tree.data[idx[ok]]; mx, my = X.mean(0), Y.mean(0); Xc, Yc = X - mx, Y - my
        U, S, Vt = np.linalg.svd(Yc.T @ Xc); D = np.diag([1, np.sign(np.linalg.det(U @ Vt))]); Rn = U @ D @ Vt; sn = float((S * np.diag(D)).sum() / (Xc ** 2).sum()) if free else float(np.sqrt(abs(np.linalg.det(A))))
        if s_h is not None: sn = float(np.clip(sn, 0.94 * s_h, 1.06 * s_h))
        A = sn * Rn; b = my - mx @ A.T
    s = float(np.sqrt(abs(np.linalg.det(A)))); th = float(np.arctan2(A[1, 0], A[0, 0]))
    return {"size": s, "turn_deg": float(np.degrees(th)), "A": A.tolist(), "shift": (b - vc @ A.T).tolist(), "coarse_score": round(score, 3), "ceiling_video_cm": cv_, "ceiling_scan_cm": cs_}


def one(name, scene, scan_path, place, data=Path("data")):
    from scipy.spatial import cKDTree
    from .. import app_video as av
    from . import door_check as dc, scene_planner as sp
    sc, how = av.scale_for(scene); m = sp.build_map(str(data / scene), scale=sc); S = dc.load_points(data / scene, m, stride=3)
    vid = np.stack([S["x"], S["y"], S["h"]], 1); scan = scan_points(str(data / scan_path)); mk = Path(str(data / scan_path) + ".marks.json")
    T = from_marks(vid, scan, np.stack([S["cx"], S["cy"]], 1), json.loads(mk.read_text())) if mk.exists() else align(vid, scan, path=np.stack([S["cx"], S["cy"]], 1))
    marked = mk.exists()
    A = np.array(T["A"]); b = np.array(T["shift"]); tree = cKDTree(scan[::3])
    # judge only where the scan has something to compare with: video points standing over the floor the scan covered
    ftree = cKDTree(scan[np.abs(scan[:, 2]) < 8][::10, :2]); df, _ = ftree.query(vid[:, :2] @ A.T + b, distance_upper_bound=25)
    keep = (vid[:, 2] > -10) & (vid[:, 2] < 250) & np.isfinite(df)
    # second fine fit, now with every point over the scanned floor (not only the wall band), matched in 3D
    sel = np.where(keep & (vid[:, 2] > 20))[0]; sel = sel[:: max(1, len(sel) // 150000)]; X = vid[sel, :2].astype(np.float64); hz = vid[sel, 2]; s0 = T["size"]
    for lim in (() if marked else (20, 14, 10, 8, 6, 6)):
        sz = float(np.sqrt(abs(np.linalg.det(A)))); d, idx = tree.query(np.c_[X @ A.T + b, hz * sz], distance_upper_bound=lim); ok = np.isfinite(d)
        if ok.sum() < 2000: break
        Y = tree.data[idx[ok], :2]; mx, my = X[ok].mean(0), Y.mean(0); Xc, Yc = X[ok] - mx, Y - my
        U, Sg, Vt = np.linalg.svd(Yc.T @ Xc); D = np.diag([1, np.sign(np.linalg.det(U @ Vt))]); sn = float(np.clip((Sg * np.diag(D)).sum() / (Xc ** 2).sum(), 0.94 * s0, 1.06 * s0))
        A = sn * (U @ D @ Vt); b = my - mx @ A.T
    T["size"] = float(np.sqrt(abs(np.linalg.det(A)))); T["A"] = A.tolist(); T["shift"] = b.tolist(); T["turn_deg"] = float(np.degrees(np.arctan2(A[1, 0], A[0, 0])))

    def dist(size_free):
        if size_free: P = np.c_[vid[:, :2] @ A.T + b, vid[:, 2] * T["size"]]
        else:      # keep the app's size: same turn, size 1, shift re-fitted so the two clouds share a centre on the matched part
            R = A / T["size"]; q = vid[:, :2] @ R.T; c0 = (vid[keep, :2] @ A.T + b).mean(0) - q[keep].mean(0); P = np.c_[q + c0, vid[:, 2]]
        d, _ = tree.query(P[keep], distance_upper_bound=60); return np.where(np.isfinite(d), d, 60.0)
    # the strict check, and the one that says whether the line-up can be believed: is the video close to each wall the scan has?
    Vt_ = cKDTree(np.c_[vid[::2, :2] @ A.T + b, vid[::2, 2] * T["size"]]); strict = {}
    for lab, selq in (("walls", (scan[:, 2] > 40) & (scan[:, 2] < 180)), ("ceiling", scan[:, 2] > 215), ("floor", np.abs(scan[:, 2]) < 8)):
        qq = scan[selq][::7]
        if len(qq) < 200: continue
        dd = np.minimum(Vt_.query(qq, distance_upper_bound=60)[0], 60); strict[lab] = {"median_cm": round(float(np.median(dd)), 1), "within_5cm_pct": round(float((dd < 5).mean()) * 100)}
    d1, d0 = dist(True), dist(False); fr = S["frame"][keep]
    per_frame = [float(np.median(d1[fr == f])) for f in np.unique(fr) if (fr == f).sum() > 200]
    out = {"name": name, "place": place, "scene": scene, "app_size_used": round(sc, 3), "size_from": how["method"], "size_factor": round(T["size"], 3),
           "true_size_vs_model_own": round(sc * T["size"], 3), "shape_cm": {"median": round(float(np.median(d1)), 1), "p90": round(float(np.percentile(d1, 90)), 1)},
           "asis_cm": {"median": round(float(np.median(d0)), 1), "p90": round(float(np.percentile(d0, 90)), 1)},
           "frames": len(per_frame), "worst_frame_median_cm": round(max(per_frame), 1) if per_frame else None, "coarse_score": T["coarse_score"], "turn_deg": round(T["turn_deg"], 1), "ceiling_video_cm": T["ceiling_video_cm"], "ceiling_scan_cm": T["ceiling_scan_cm"],
           "within_10cm_pct": round(float((d1 < 10).mean()) * 100), "within_5cm_pct": round(float((d1 < 5).mean()) * 100), "points_compared": int(keep.sum()), "scan_to_video": strict, "started_from": T.get("from", "blind search"), "size_from_two_clicks": T.get("size_from_two_clicks"),
           "lined_up": bool(strict.get("walls", {}).get("within_5cm_pct", 0) >= 50)}
    (data / "eval" / "pairs").mkdir(parents=True, exist_ok=True)
    (data / "eval" / "pairs" / f"{name}.json").write_text(json.dumps(dict(out, A=T["A"], shift=T["shift"], basis=[list(map(float, v)) for v in m["basis"][:3]], floor=m["basis"][3], per_frame_median_cm=per_frame), indent=1))
    return out


def main():
    data = Path("data"); only = set(sys.argv[1:]); res = []
    for name, scene, scan, place in PAIRS:
        if only and name not in only: continue
        if not (data / scene / "scene.npz").exists() or not (data / scan).exists(): print(name, "missing, skipped", flush=True); continue
        t = time.time()
        try: r = one(name, scene, scan, place, data); r["seconds"] = round(time.time() - t); res.append(r); print(json.dumps(r), flush=True)
        except Exception as e: print(name, "failed", type(e).__name__, e, flush=True)
    (data / "eval").mkdir(parents=True, exist_ok=True)
    if not only: (data / "eval" / "pairs.json").write_text(json.dumps(res, indent=1)); (data / "eval" / "pairs_finished.txt").write_text("done")


if __name__ == "__main__":
    main()
