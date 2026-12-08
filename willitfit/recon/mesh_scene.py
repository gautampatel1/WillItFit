"""Compare the phone's own 3D model with the map built from raw depth, for one walk filmed in the phone app.

The app (capture format 2) also saves ARKit's fused mesh (mesh/vertices.f32, faces.u32, classes.u8), the flat
surfaces it found (meta.json "planes") and a smoothed depth map per frame. This module does not change the verdict.
It answers, per walk: does the mesh give the same floor level, the same door widths and the same room to spare as
the depth map? Run it on walks whose doors were measured with a tape before deciding which source to trust.

    python -m willitfit.recon.mesh_scene data/captures/cap_... [width depth height]   -> prints and writes mesh_check.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

LABELS = {0: "none", 1: "wall", 2: "floor", 3: "ceiling", 4: "table", 5: "seat", 6: "window", 7: "door"}


def read_mesh(capture_dir):
    """Vertices in cm (world), faces (corner numbers), one label per face. None if this walk has no mesh."""
    d = Path(capture_dir) / "mesh"
    if not (d / "vertices.f32").exists() or not (d / "faces.u32").exists(): return None
    V = np.fromfile(d / "vertices.f32", np.float32).reshape(-1, 3).astype(np.float64) * 100.0
    F = np.fromfile(d / "faces.u32", np.uint32).reshape(-1, 3).astype(np.int64)
    C = np.fromfile(d / "classes.u8", np.uint8) if (d / "classes.u8").exists() else np.zeros(len(F), np.uint8)
    if len(C) != len(F): C = np.zeros(len(F), np.uint8)
    if len(V) == 0 or len(F) == 0 or F.max() >= len(V): return None
    return V, F, C


def sample(V, F, C, per_cm2=1.0, seed=0, thick_cm=2.5):
    """Points spread evenly over the mesh surface (about one per square centimetre), each with its face's label."""
    a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]; area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    rng = np.random.default_rng(seed); n = rng.poisson(area * per_cm2); face = np.repeat(np.arange(len(F)), n)
    r1 = np.sqrt(rng.random(len(face))); r2 = rng.random(len(face))
    p = (1 - r1)[:, None] * a[face] + (r1 * (1 - r2))[:, None] * b[face] + (r1 * r2)[:, None] * c[face]
    nrm = np.cross(b - a, c - a); nrm /= np.maximum(np.linalg.norm(nrm, axis=1), 1e-9)[:, None]
    p = p + nrm[face] * rng.uniform(-thick_cm, thick_cm, len(face))[:, None]          # a mesh wall has no thickness; the map drops obstacles one cell thin as noise
    return p.astype(np.float32), C[face]


def mesh_map(m, pts, floor=None, keep_swept=False):
    """The same map grid as m (built from depth), filled from mesh points instead."""
    a, b, up, fl = m["basis"]; res = m["res"]; ny, nx = m["shape"]; fl = fl if floor is None else floor
    ix = ((pts @ a - m["x0"]) / res).astype(int); iy = ((pts @ b - m["y0"]) / res).astype(int); ok = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny)
    m2 = dict(m); m2.update(ix=ix[ok], iy=iy[ok], hh=(pts @ up)[ok] - fl, basis=(a, b, up, float(fl)), swept=m.get("swept") if keep_swept else None, cam_h=float(m["cam_h"] + m["basis"][3] - fl))
    return m2


def narrow_points(m, item_h, below_cm=140.0, apart_cm=100.0):
    """Walk the camera's path and measure the open width across it; return the local narrowest places."""
    from . import scene_planner as sp
    blocked = sp.blocked_for_height(m, item_h); c = m["cam"]; res = m["res"]
    step = np.linalg.norm(np.diff(c, axis=0), axis=1) * res; dist = np.r_[0, np.cumsum(step)]; w = np.full(len(c), np.inf)
    for i in range(len(c)):
        j0 = max(0, i - 3); j1 = min(len(c) - 1, i + 3); t = c[j1] - c[j0]; n = np.linalg.norm(t)
        if n < 1e-6: continue
        best = np.inf
        for turn in (-20, -10, 0, 10, 20):          # the walker rarely crosses a doorway exactly square-on
            r = np.radians(turn); nrm = np.array([-t[1], t[0]]) / n; nrm = np.array([nrm[0] * np.cos(r) - nrm[1] * np.sin(r), nrm[0] * np.sin(r) + nrm[1] * np.cos(r)])
            best = min(best, sp._free_width(blocked, c[i], nrm, res))
        w[i] = best
    out = []
    for i in np.argsort(w):
        if w[i] > below_cm: break
        if all(abs(dist[i] - o["at_m"] * 100) > apart_cm for o in out): out.append({"at_m": round(float(dist[i]) / 100, 1), "width_cm": round(float(w[i]), 1)})
    return sorted(out, key=lambda o: o["at_m"])


def plane_floor(meta, up, near_cm):
    """Height of the floor from the flat surfaces the phone found: the lowest large horizontal one under the walk."""
    hs = []
    for p in meta.get("planes") or []:
        if p.get("alignment") != "horizontal": continue
        T = np.array(p["pose"], float).reshape(4, 4); cen = (T @ np.r_[np.array(p["center"], float), 1.0])[:3] * 100.0
        size = float(p["size"][0]) * float(p["size"][1])
        if p.get("kind") in ("floor", "none") and size > 0.5: hs.append((float(cen @ up), size, p.get("kind")))
    hs = [h for h in hs if h[0] < near_cm - 60]          # well below the phone
    if not hs: return None
    floors = [h for h in hs if h[2] == "floor"] or hs
    return float(sum(h[0] * h[1] for h in floors) / sum(h[1] for h in floors))


def smooth_stats(capture_dir, meta, every=10):
    """How far the smoothed depth sits from the raw depth, over the trusted readings closer than 2.2 m."""
    d = Path(capture_dir); gaps = []
    for f in (meta.get("frames") or [])[::every]:
        if "smooth_depth_file" not in f or not (d / f["smooth_depth_file"]).exists(): continue
        raw = np.fromfile(d / f["depth_file"], np.float32); sm = np.fromfile(d / f["smooth_depth_file"], np.float32)
        if raw.shape != sm.shape: continue
        ok = (raw > 0.2) & (raw < 2.2) & np.isfinite(raw) & np.isfinite(sm)
        if ok.sum() > 100: gaps.append(np.abs(sm[ok] - raw[ok]) * 100.0)
    if not gaps: return None
    g = np.concatenate(gaps); return {"frames": len(gaps), "median_gap_cm": round(float(np.median(g)), 2), "p95_gap_cm": round(float(np.percentile(g, 95)), 2)}


def compare(capture_dir, dims=None):
    from . import scene_planner as sp
    d = Path(capture_dir); meta = json.loads((d / "meta.json").read_text()); out = {"format": meta.get("format"), "mesh": meta.get("mesh")}
    out["smoothed_depth"] = smooth_stats(d, meta)
    mesh = read_mesh(d)
    if mesh is None: out["note"] = "this walk has no 3D model from the phone (filmed with the older app)"; return out
    V, F, C = mesh; pts, lab = sample(V, F, C)
    out["labels_share_pct"] = {LABELS.get(int(k), str(k)): round(float((C == k).mean()) * 100, 1) for k in np.unique(C)}
    m = sp.build_map(str(d), scale=1.0); a, b, up, fl = m["basis"]; item_h = float(dims[2]) if dims else 96.0
    floors = {"depth_map_cm": 0.0}
    fp = pts[lab == 2]
    if len(fp) > 500: floors["mesh_floor_faces_cm"] = round(float(np.median(fp @ up)) - fl, 1)
    pf = plane_floor(meta, up, float(np.median(m["cam_h"] + fl)))
    if pf is not None: floors["phone_floor_plane_cm"] = round(pf - fl, 1)
    out["floor_level_relative_to_depth_map"] = floors
    new_floor = pf if pf is not None else (float(np.median(fp @ up)) if len(fp) > 500 else fl)
    mm = mesh_map(m, pts, floor=new_floor); mb = mesh_map(m, pts, floor=new_floor, keep_swept=True)
    out["narrow_points"] = {"depth_map": narrow_points(m, item_h), "mesh_only": narrow_points(mm, item_h), "mesh_with_seen_through_space": narrow_points(mb, item_h)}
    if dims:
        res = {}
        for name, mi in (("depth_map", m), ("mesh_only", mm), ("mesh_with_seen_through_space", mb)):
            try:
                mi = dict(mi); mi["carriers"] = True; side, _ = sp.room_to_spare(mi, [float(x) for x in dims]); res[name] = round(float(side), 1)
            except Exception as e: res[name] = f"failed: {e}"
        out["room_to_spare_cm"] = res
    (d / "mesh_check.json").write_text(json.dumps(out, indent=1)); return out


if __name__ == "__main__":
    print(json.dumps(compare(sys.argv[1], [float(x) for x in sys.argv[2:5]] if len(sys.argv) >= 5 else None), indent=1))
