"""Automatic real-world scale for a walk-through video, with no clicks.

Idea: the walker passes under door heads. Interior door openings are a standard height
(203 cm / 80 in in the US), so the overhead clearance at each doorway is a ruler that
is already in the video. We read the overhead clearance along the walked route, find
the dips (door heads), and scale the scene so they come out at the standard height.
Camera height and ceiling height are used only as sanity checks.

    python -m willitfit.recon.auto_scale <scene_dir>
"""
from __future__ import annotations
import sys
import numpy as np
from .clearance_profile import load, refine_up, smooth
from . import us_home

DOOR_CM = 203.0
VERSION = 5


def overhead_profile(pts, cams, up, step=5.0, half_w=14.0, slab=6.0):
    """Lowest thing above the route at each step, as height above the floor (scene units)."""
    _, floor = refine_up(pts, cams, up)
    a = np.cross(up, [1.0, 0, 0])
    if np.linalg.norm(a) < 0.3: a = np.cross(up, [0, 1.0, 0])
    a /= np.linalg.norm(a); b = np.cross(up, a)
    h = pts @ up - floor
    keep = h > 40                                    # only things above knee height matter here
    xy = np.stack([pts[keep] @ a, pts[keep] @ b], 1); h = h[keep]
    cxy = smooth(np.stack([cams @ a, cams @ b], 1), 5); ch = cams @ up - floor
    seg = np.linalg.norm(np.diff(cxy, axis=0), axis=1); s_cam = np.r_[0, np.cumsum(seg)]
    s = np.arange(0, s_cam[-1], step)
    path = np.stack([np.interp(s, s_cam, cxy[:, 0]), np.interp(s, s_cam, cxy[:, 1])], 1)
    hc = np.interp(s, s_cam, ch); view = np.interp(s, s_cam, np.arange(len(cams)))
    over = np.full(len(s), np.nan)
    for i in range(len(s)):
        j0, j1 = max(0, i - 6), min(len(s) - 1, i + 6)
        t = path[j1] - path[j0]; n = np.linalg.norm(t)
        if n < 1e-6: continue
        t /= n; d = xy - path[i]
        m = (np.abs(d @ t) < slab) & (np.abs(d[:, 0] * -t[1] + d[:, 1] * t[0]) < half_w) & (h > hc[i] + 8)
        if m.sum() >= 25: over[i] = np.percentile(h[m], 4)
    return s, over, hc, view


def door_heads(s, over, min_drop=18.0, max_len=90.0):
    """Short dips of the overhead clearance below the surrounding ceiling."""
    ok = ~np.isnan(over)
    if ok.sum() < 10: return []
    ceil = np.nanpercentile(over, 85)
    low = ok & (over < ceil - min_drop)
    out, i = [], 0
    while i < len(s):
        if low[i]:
            j = i
            while j + 1 < len(s) and (low[j + 1] or (j + 2 < len(s) and low[j + 2])): j += 1
            if s[j] - s[i] <= max_len:
                seg = over[i:j + 1]; seg = seg[~np.isnan(seg)]
                out.append(dict(s=float((s[i] + s[j]) / 2), head=float(np.median(seg)), length=float(s[j] - s[i]), i=int((i + j) // 2)))
            i = j + 1
        else:
            i += 1
    return out


def estimate(scene_dir=None, loaded=None):
    pts, cams, up, names = loaded or load(scene_dir)
    s, over, hc, view = overhead_profile(pts, cams, up)
    doors = door_heads(s, over)
    ceil = float(np.nanpercentile(over, 85)) if np.isfinite(over).any() else float("nan")
    cam_h = float(np.median(hc))
    res = dict(doors=[dict(d, view=int(round(view[d["i"]]))) for d in doors], ceiling_raw=ceil, camera_height_raw=cam_h)
    if doors:
        allh = np.array([d["head"] for d in doors])
        # Which dips are real doors? Not simply the lowest: a coat on a door, a closet shelf or a low lamp also
        # dip. Try each dip as "the 203 cm door" and keep the one that makes the rest of the scene sensible
        # (phone held at a human height, ceiling a real ceiling, close to the model's own size); among equals,
        # the height most dips share, then the one nearest the model's own size.
        best = None; C = ceil if np.isfinite(ceil) else None; H = cam_h if np.isfinite(cam_h) else None
        for h0 in sorted(set(np.round(allh, 1))):
            grp = allh[np.abs(allh / h0 - 1) <= 0.04]; k = DOOR_CM / float(np.mean(grp))
            chk = us_home.scale_checks(k, None, C, H); ok = sum(c["ok"] for c in chk)
            key = (ok, len(grp), -abs(k - 1.0))            # last resort: the one nearest the model's own idea of size
            if best is None or key > best[0]: best = (key, grp, ok == len(chk))
        heads = best[1]; lo, hi = heads.min() * 0.999, heads.max() * 1.001
        own_ok = all(c["ok"] for c in us_home.scale_checks(1.0, None, C, H))
        if not best[2] and own_ok:
            # No dip gives a sensible scene when taken as a 203 cm door (an outdoor corridor, arches, tall openings),
            # but the model's own sense of size does. Use that, and say so.
            for d in doors: d["is_door"] = False
            res["doors"] = [dict(d, view=int(round(view[d["i"]]))) for d in doors]
            res.update(scale=1.0, method="own size", door_head_raw=None, spread=None, warnings=[], confidence="low", n_doors=0, v=VERSION,
                       checks=us_home.scale_checks(1.0, None, C, H))
            return res
        for d in doors: d["is_door"] = bool(lo <= d["head"] <= hi)
        res["doors"] = [dict(d, view=int(round(view[d["i"]]))) for d in doors]
        head = float(np.mean(heads))
        res.update(scale=DOOR_CM / head, method="door heads", door_head_raw=head,
                   spread=float(np.ptp(heads) / head) if len(heads) > 1 else None)
    else:
        # no door on the route: fall back on what the ceiling and the phone height allow in a US home
        k = us_home.fallback_scale(ceil if np.isfinite(ceil) else None, cam_h if np.isfinite(cam_h) else None)
        res.update(scale=k, method="typical home sizes" if k else "none", door_head_raw=None, spread=None)
        if k:
            res.update(warnings=[], confidence="low", n_doors=0, v=VERSION,
                       checks=us_home.scale_checks(k, None, ceil if np.isfinite(ceil) else None, cam_h if np.isfinite(cam_h) else None))
            return res
    if res["scale"]:
        k = res["scale"]; warn = []
        if not 105 <= cam_h * k <= 175: warn.append(f"phone height comes out at {cam_h * k:.0f} cm, which is unusual")
        if not 215 <= ceil * k <= 330: warn.append(f"ceiling comes out at {ceil * k:.0f} cm, which is unusual")
        res["warnings"] = warn
        res["confidence"] = "low" if warn else ("good" if len(heads) >= 2 else "fair")
        res["n_doors"] = int(len(heads))
        res["checks"] = us_home.scale_checks(k, res["door_head_raw"], ceil if np.isfinite(ceil) else None, cam_h if np.isfinite(cam_h) else None)
    res["v"] = VERSION
    return res


if __name__ == "__main__":
    r = estimate(sys.argv[1])
    print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()})
