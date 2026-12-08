"""Make a reconstruction obey the lens written in the video file.

The model treats a stated lens as a hint and can drift 15-25% away from it. Here the model's depth for
every pixel and its camera positions are kept, but each pixel's direction is recomputed from the true lens,
and the 3D points are rebuilt from that. No graphics card needed.

    python -m willitfit.recon.enforce_lens NAME [NAME ...]     (folders under data/uploads; then scores the test set)
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np

DRIFT = 0.05      # only touch a reconstruction whose lens is further than this from the lens in the file


def enforce(npz, frac):
    npz = Path(npz); z = np.load(npz, allow_pickle=True); d = {k: z[k] for k in z.files}
    P = d["pts3d"].astype(np.float32); T = d["poses"].astype(np.float64); H, W = P.shape[1:3]; f = float(frac) * min(H, W)
    was = float(np.median(d["intrinsics"][:, 0, 0]))
    if abs(was / f - 1) <= DRIFT: return {"changed": False, "lens_was_pct_of_file": round(was / f * 100, 1)}
    keep = npz.with_name("scene_before_enforce.npz")
    if not keep.exists(): shutil.copyfile(npz, keep)
    u, v = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32)); x = (u - (W - 1) / 2) / f; y = (v - (H - 1) / 2) / f
    for i in range(len(P)):
        R = T[i, :3, :3].astype(np.float32); t = T[i, :3, 3].astype(np.float32)
        zc = ((P[i] - t) @ R)[..., 2]                                  # depth along the camera's own forward axis
        P[i] = np.stack([x * zc, y * zc, zc], -1) @ R.T + t
    K = np.array([[f, 0, (W - 1) / 2], [0, f, (H - 1) / 2], [0, 0, 1]], np.float32)
    d["pts3d"] = P; d["valid"] = d["valid"] & np.all(np.isfinite(P), axis=-1); d["intrinsics"] = np.repeat(K[None], len(P), 0)
    np.savez_compressed(npz, **d)
    return {"changed": True, "lens_was_pct_of_file": round(was / f * 100, 1)}


def scene(sd):
    """Apply to a scene folder and its second reconstruction, using the lens recorded for the upload."""
    from .lens_fix import _file_lens
    sd = Path(sd); meta = _file_lens(sd)
    if not meta: return None
    out = {}
    for n, p in (("main", sd / "scene.npz"), ("second", sd / "alt" / "scene.npz")):
        if p.exists():
            out[n] = enforce(p, meta["fx_fraction"])
            if out[n]["changed"] and (p.parent / "auto_scale.json").exists(): (p.parent / "auto_scale.json").unlink()
    lj = sd / "lens.json"; info = json.loads(lj.read_text()) if lj.exists() else {}
    info["lens_enforced"] = out; lj.write_text(json.dumps(info, indent=1)); return out


def main():
    for name in sys.argv[1:]:
        d = Path("data/uploads") / name
        for s in sorted(d.glob("sec*")): print(name, s.name, scene(s), flush=True)
    from . import eval_set
    eval_set.main()


if __name__ == "__main__":
    main()
