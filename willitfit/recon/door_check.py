"""Two direct checks on the 3D points at a doorway, independent of the plan map.

moved(S, m)        Did the walk pass through something that was solid earlier (or later) in the same video?
                   That is a door that was shut or swinging while filming: the opening cannot be measured.
jamb_width(S, m, x, y)   Width of the opening measured straight from the points on its two sides, at several
                   heights, in centimetres, with how much the heights disagree.
S is load_points(scene_dir, scale); m is the map from scene_planner.build_map (same scale).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np


def load_points(scene_dir, m, stride=2):
    s = np.load(Path(scene_dir) / "scene.npz", allow_pickle=True); a, b, up, floor = m["basis"]; sc = m["scale"]
    V = s["valid"][:, ::stride, ::stride]; P = s["pts3d"][:, ::stride, ::stride].astype(np.float32) * sc
    fr = np.repeat(np.arange(len(V)), V.reshape(len(V), -1).sum(1)); P = P[V]
    cam = s["poses"][:, :3, 3].astype(np.float32) * sc
    f32 = lambda v: np.asarray(v, np.float32)
    return {"x": P @ f32(a), "y": P @ f32(b), "h": P @ f32(up) - floor, "frame": fr,
            "cx": cam @ f32(a), "cy": cam @ f32(b), "ch": cam @ f32(up) - floor}


def _route(S):
    c = np.stack([S["cx"], S["cy"]], 1); d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))]; return c, d


def moved(S, radius=14.0, gap=4, need=120):
    """Places where the camera passed through points other frames saw as solid, between knee and chest height."""
    c, d = _route(S); body = (S["h"] > 45) & (S["h"] < 125); x, y, fr = S["x"][body], S["y"][body], S["frame"][body]; hits = []
    for i in range(len(c)):
        near = ((x - c[i, 0]) ** 2 + (y - c[i, 1]) ** 2 < radius ** 2) & (np.abs(fr - i) >= gap)
        n = int(near.sum()); k = len(np.unique(fr[near])) if n else 0
        if n >= need and k >= 2: hits.append((i, n, k))
    out, grp = [], []
    for h in hits + [None]:
        if h is not None and (not grp or h[0] - grp[-1][0] <= 2): grp.append(h); continue
        if grp:
            i = grp[int(np.argmax([g[1] for g in grp]))][0]
            out.append({"at_m": round(float(d[i]) / 100, 1), "frame": int(i), "points": int(max(g[1] for g in grp)), "seen_from_frames": int(max(g[2] for g in grp)),
                        "x": float(c[i, 0]), "y": float(c[i, 1])})
        grp = [h] if h is not None else []
    return out


def jamb_width(S, m, x_cell, y_cell, half_slab=9.0, reach=110.0, across=None):
    """x_cell, y_cell: the doorway's place on the plan map (cells). Measures across the walking direction there."""
    c, d = _route(S); res = m["res"]; p = np.array([m["x0"] + x_cell * res, m["y0"] + y_cell * res])
    i = int(np.argmin(np.linalg.norm(c - p, axis=1))); j0 = int(np.searchsorted(d, d[i] - 45)); j1 = min(len(c) - 1, int(np.searchsorted(d, d[i] + 45)))
    t = c[j1] - c[max(0, j0)]; n = np.linalg.norm(t)
    if n < 15: return None
    t = t / n; ac = np.array([-t[1], t[0]]); best = None
    if across is not None:          # the opening's own facing is known: measure along it, not across the walk
        ac = np.asarray(across, float) / (np.linalg.norm(across) + 1e-9); t = np.array([ac[1], -ac[0]])
    for shift in (-20, -10, 0, 10, 20):                       # the opening is where the gap is narrowest along the walk
        o = c[i] + shift * t; al = (S["x"] - o[0]) * t[0] + (S["y"] - o[1]) * t[1]; sl = np.abs(al) < half_slab
        u = ((S["x"] - o[0]) * ac[0] + (S["y"] - o[1]) * ac[1])[sl]; h = S["h"][sl]; ws = []
        for lo in range(40, 170, 20):
            ub = u[(h >= lo) & (h < lo + 20) & (np.abs(u) < reach)]
            if len(ub) < 30: continue
            hist = np.bincount((ub + reach).astype(int), minlength=int(2 * reach) + 1); occ = hist >= max(3, 0.02 * hist.max())
            run = occ & np.roll(occ, 1) & np.roll(occ, -1); k0 = int(reach)
            L = np.where(run[:k0 - 8])[0]; R = np.where(run[k0 + 8:])[0]
            if len(L) and len(R): ws.append((R[0] + k0 + 8 - 1) - (L[-1] + 1))
        if len(ws) >= 3:
            w = float(np.median(ws)); sp = float(np.median(np.abs(np.array(ws) - w)) * 1.48)
            if w < 40: continue                                # something stood in the opening: not a credible width
            if best is None or w < best["width"]: best = {"width": round(w, 1), "spread": round(sp, 1), "bands": len(ws), "shift_cm": shift, "at_m": round(float(d[i]) / 100, 1)}
    return best


MOVED_POINTS, MOVED_FRAMES = 4000, 4      # provisional: from one video with a door shut while filming and one with all doors open


def review(scene_dir, m, marks):
    """Run both checks. Upgrades each doorway's width to the direct jamb measurement when that is steady
    (keeps the map's value as map_width), and returns the places where a door was shut or moving."""
    S = load_points(scene_dir, m); res = m["res"]; mc = m["cam"]; ms = np.r_[0, np.cumsum(np.linalg.norm(np.diff(mc, axis=0), axis=1))] * res
    shut = []
    for q in moved(S):
        if q["points"] >= MOVED_POINTS and q["seen_from_frames"] >= MOVED_FRAMES:
            k = int(np.argmin(np.linalg.norm(mc - np.array([(q["x"] - m["x0"]) / res, (q["y"] - m["y0"]) / res]), axis=1)))
            shut.append({"at_m": round(float(ms[k]) / 100, 1), "x": float(mc[k, 0]), "y": float(mc[k, 1])})
    for q in marks:
        if q.get("kind") != "doorway" or q.get("at_m") is None: continue
        j = jamb_width(S, m, q["x"], q["y"], across=q["dir"] if q.get("squared") else None)
        if j and abs(j["width"] - q["width"]) > 12.0:
            q["width_unsure"] = True; q["jamb_width"] = j["width"]            # the two ways of measuring disagree: keep the map's value, flagged
        elif j and j["bands"] >= 5 and j["spread"] <= 4.0 and j["width"] <= 200:
            q["map_width"] = q["width"]; q["width"] = j["width"]; q["width_from"] = "jambs"; q["width_spread"] = j["spread"]
            if "text" in q: q["text"] = q["text"].replace(f"{q['map_width']:.0f} cm", f"{j['width']:.0f} cm")
        if any(abs(q["at_m"] - z["at_m"]) < 1.0 for z in shut): q["shut"] = True
    return shut
