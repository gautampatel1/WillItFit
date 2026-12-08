"""Automatic clearance profile along the walked route. No labels, no clicks.

The camera positions give the route. At every step along it we cut a thin slice of the
3D scene across the direction of travel and measure the free width (wall to wall, at
furniture height) and the free height (floor to ceiling). Local minima of the width
are the choke points.

    python -m willitfit.recon.clearance_profile <scene_dir> [--scale 1.0] [--out out_dir]
"""
from __future__ import annotations
import argparse, json, os
import numpy as np


_ARR = {}


def scene_arrays(scene_dir, keys=("pts3d", "valid", "poses", "names", "see")):
    """The big arrays of a scene, unpacked once and kept: unpacking scene.npz takes several seconds and one check
    asks for it many times. Only the most recent scene is kept, and a rebuilt file is read again."""
    f = os.path.join(scene_dir, "scene.npz"); key = (os.path.abspath(f), os.path.getmtime(f))
    if key not in _ARR:
        z = np.load(f, allow_pickle=True); _ARR.clear(); _ARR[key] = {k: z[k] for k in keys if k in z.files}
    return _ARR[key]


def load(scene_dir, stride=2, max_pts=1_500_000, seed=0, views=None):
    """views: optional list of frame indices whose points to use (the route always uses every camera)."""
    s = scene_arrays(scene_dir)
    P, V, poses = s["pts3d"], s["valid"], s["poses"]
    if views is not None: P, V = P[views], V[views]
    pts = P[:, ::stride, ::stride][V[:, ::stride, ::stride]].astype(np.float32)
    if len(pts) > max_pts:
        pts = pts[np.random.default_rng(seed).choice(len(pts), max_pts, replace=False)]
    cams = poses[:, :3, 3].astype(np.float64)
    up = -poses[:, :3, 1].mean(0); up /= np.linalg.norm(up)
    up, _ = refine_up(pts, cams, up)
    return pts, cams, up, [str(n) for n in s["names"]]


def refine_up(pts, cams, up0, iters=600, tol=3.0, seed=0):
    """The floor is the largest flat surface below the cameras whose normal is near up0.
    Returns (up, floor_offset) with floor points satisfying p @ up ~= floor_offset."""
    rng = np.random.default_rng(seed)
    P = pts[rng.choice(len(pts), min(len(pts), 120_000), replace=False)].astype(np.float64)
    P = P[P @ up0 < np.median(cams @ up0) - 40]
    if len(P) < 500: return up0, float(np.percentile(pts @ up0, 5))
    best = (0, up0, float(np.median(P @ up0)))
    for _ in range(iters):
        a, b, c = P[rng.choice(len(P), 3, replace=False)]
        n = np.cross(b - a, c - a); ln = np.linalg.norm(n)
        if ln < 1e-6: continue
        n /= ln
        if n @ up0 < 0: n = -n
        if n @ up0 < 0.82: continue                      # within about 35 degrees of the first guess
        d = a @ n
        if np.median(cams @ n) - d < 60: continue        # cameras must be well above it
        k = int((np.abs(P @ n - d) < tol).sum())
        if k > best[0]: best = (k, n, d)
    k, n, d = best
    inl = P[np.abs(P @ n - d) < tol]
    if len(inl) > 50:                                    # least-squares polish
        c0 = inl.mean(0); _, _, vt = np.linalg.svd(inl - c0, full_matrices=False)
        n2 = vt[-1] if vt[-1] @ n > 0 else -vt[-1]; n, d = n2, float(c0 @ n2)
    return n, float(d)


def smooth(x, k=5):
    pad = np.pad(x, ((k // 2, k // 2), (0, 0)), mode="edge")
    return np.stack([np.convolve(pad[:, i], np.ones(k) / k, mode="valid") for i in range(x.shape[1])], 1)


def profile(pts, cams, up, step=10.0, slab=10.0, band=(25.0, 175.0), bin_cm=4.0, max_half=300.0):
    """Returns a list of dicts along the route (all lengths in the scene's own cm)."""
    h_pts = pts @ up
    h_cam = cams @ up
    # horizontal basis
    a = np.cross(up, [1.0, 0, 0]); a = a / np.linalg.norm(a) if np.linalg.norm(a) > 0.3 else np.cross(up, [0, 1.0, 0]) / np.linalg.norm(np.cross(up, [0, 1.0, 0]))
    b = np.cross(up, a)
    xy_pts = np.stack([pts @ a, pts @ b], 1)
    xy_cam = smooth(np.stack([cams @ a, cams @ b], 1), 5)
    seg = np.linalg.norm(np.diff(xy_cam, axis=0), axis=1); s_cam = np.r_[0, np.cumsum(seg)]
    if s_cam[-1] < 50:  # barely moved
        return []
    s = np.arange(0, s_cam[-1], step)
    path = np.stack([np.interp(s, s_cam, xy_cam[:, 0]), np.interp(s, s_cam, xy_cam[:, 1])], 1)
    hc = np.interp(s, s_cam, h_cam)
    view = np.interp(s, s_cam, np.arange(len(cams)))
    out = []; last_floor = None
    for i in range(len(s)):
        j0, j1 = max(0, i - 3), min(len(s) - 1, i + 3)
        t = path[j1] - path[j0]; n = np.linalg.norm(t)
        if n < 1e-6: continue
        t /= n; nrm = np.array([-t[1], t[0]])
        d = xy_pts - path[i]
        along = d @ t; lat = d @ nrm
        near = (np.abs(along) < slab / 2) & (np.abs(lat) < max_half)
        if near.sum() < 80: continue
        lat_n, h_n = lat[near], h_pts[near]
        # floor and ceiling under/over the route (central strip)
        mid = np.abs(lat_n) < 25
        hm = h_n[mid]
        below, above = hm[hm < hc[i] - 40], hm[hm > hc[i] + 20]
        if len(below) >= 30:
            floor = np.percentile(below, 10); last_floor = floor - hc[i]
        elif last_floor is not None:
            floor = hc[i] + last_floor      # floor not seen in this slice: reuse the camera-to-floor drop
        else:
            continue
        ceil = np.percentile(above, 10) if len(above) >= 30 else np.nan
        # walls: first lateral bin on each side with a tall, dense column of points
        inb = (h_n > floor + band[0]) & (h_n < floor + band[1])
        lb, hb = lat_n[inb], h_n[inb] - floor
        edges = np.arange(0, max_half + bin_cm, bin_cm)
        dens = max(12, int(0.004 * inb.sum()))
        side = {}
        for sgn, name in ((1, "left"), (-1, "right")):
            x = sgn * lb; side[name] = np.nan
            for e0 in edges[:-1]:
                m = (x >= e0) & (x < e0 + bin_cm)
                if m.sum() >= dens and np.ptp(hb[m]) > 60:
                    # refine: robust inner face of that wall
                    w = x[(x >= e0 - bin_cm) & (x < e0 + 2 * bin_cm)]
                    side[name] = float(np.percentile(w, 15)); break
        width = side["left"] + side["right"]
        out.append(dict(s=float(s[i]), width=float(width), left=side["left"], right=side["right"],
                        height=float(ceil - floor) if ceil == ceil else np.nan, view=float(view[i]),
                        x=float(path[i, 0]), y=float(path[i, 1])))
    return out


def choke_points(prof, min_sep=80.0, prominence=8.0):
    """Local minima of the width profile (median-filtered), at least min_sep apart."""
    if not prof: return []
    end = prof[-1]["s"]
    # ignore the first and last half metre (the walker starts and stops facing a wall) and junk slices
    P = [p for p in prof if p["width"] is not None and p["width"] == p["width"] and p["width"] > 40 and 30 <= p["s"] <= end]
    if len(P) < 5: return []
    w = np.array([p["width"] for p in P]); s = np.array([p["s"] for p in P])
    wf = np.array([np.median(w[max(0, i - 1):i + 2]) for i in range(len(w))])
    cands = []
    for i in range(len(wf)):
        lo, hi = s[i] - min_sep, s[i] + min_sep
        nb = (s >= lo) & (s <= hi)
        if wf[i] <= wf[nb].min() + 1e-6 and wf[nb].max() - wf[i] >= prominence:
            if cands and s[i] - cands[-1]["s"] < min_sep: continue
            cands.append(dict(P[i], width=float(wf[i])))
    return cands


def turns(prof, window=100.0, min_angle=55.0, min_sep=150.0):
    """Places where the walked route changes direction by more than min_angle degrees
    within +/- window cm. Returns dicts with s, angle, arm_in, arm_out, height."""
    P = [p for p in prof if p.get("x") is not None]
    if len(P) < 12: return []
    s = np.array([p["s"] for p in P]); xy = np.array([[p["x"], p["y"]] for p in P])
    w = np.array([p["width"] if p["width"] is not None and p["width"] == p["width"] and p["width"] > 40 else np.nan for p in P])
    h = np.array([p["height"] if p["height"] is not None and p["height"] == p["height"] else np.nan for p in P])

    def heading(a, b):
        m = (s >= a) & (s <= b)
        if m.sum() < 3: return None
        d = xy[m][-1] - xy[m][0]
        return None if np.linalg.norm(d) < 25 else d / np.linalg.norm(d)

    cands = []
    for i in range(len(P)):
        hin, hout = heading(s[i] - 2 * window, s[i] - window / 3), heading(s[i] + window / 3, s[i] + 2 * window)
        if hin is None or hout is None: continue
        ang = np.degrees(np.arccos(np.clip(hin @ hout, -1, 1)))
        if ang >= min_angle: cands.append((ang, i))
    out = []
    for ang, i in sorted(cands, reverse=True):
        if any(abs(s[i] - o["s"]) < min_sep for o in out): continue
        mi, mo = (s >= s[i] - 2 * window) & (s <= s[i] - window / 3), (s >= s[i] + window / 3) & (s <= s[i] + 2 * window)
        if np.isnan(w[mi]).all() or np.isnan(w[mo]).all(): continue
        hh = np.nanmin(h[mi | mo]) if not np.isnan(h[mi | mo]).all() else np.nan
        out.append(dict(s=float(s[i]), angle=float(ang), arm_in=float(np.nanpercentile(w[mi], 25)),
                        arm_out=float(np.nanpercentile(w[mo], 25)), height=float(hh), view=P[i]["view"]))
    return sorted(out, key=lambda o: o["s"])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene_dir"); ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    pts, cams, up, names = load(a.scene_dir)
    prof = profile(pts, cams, up)
    for p in prof:
        for k in ("s", "width", "left", "right", "height"): p[k] = p[k] * a.scale if p[k] == p[k] else None
    ch = choke_points([p for p in prof if p["width"] is not None])
    out = a.out or a.scene_dir
    os.makedirs(out, exist_ok=True)
    json.dump(dict(scale=a.scale, profile=prof, choke_points=ch), open(os.path.join(out, "clearance_profile.json"), "w"), indent=1)
    ws = [p["width"] for p in prof if p["width"] is not None and p["width"] > 40]
    print(f"{a.scene_dir}: route {prof[-1]['s']/100:.1f} m, {len(prof)} slices, width min {min(ws):.0f} median {np.median(ws):.0f} cm")
    for c in ch:
        hh = f"{c['height']:.0f}" if c["height"] else "?"
        print(f"  choke at {c['s']/100:5.1f} m: width {c['width']:6.1f} cm  height {hh} cm  near frame {names[int(round(c['view']))]}")


if __name__ == "__main__":
    main()
