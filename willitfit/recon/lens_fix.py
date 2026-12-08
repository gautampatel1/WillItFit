"""Part of the upload pipeline: repair a scene whose camera lens the model could not pin down.

Each reconstruction model also estimates the lens (how wide the camera sees) for every frame. It is one
camera, so the estimate should be the same in every frame. When one model's estimate wobbles badly
(more than WOBBLE from frame to frame) its geometry cannot be trusted. Then:
  * both reconstructions are rebuilt, this time TOLD the lens the steadier model found;
  * the steadier model's reconstruction becomes the main one (the one the pictures and the map come from);
  * the unsteady one is kept only as a note, not used for the verdict.
If both wobble, nothing is rebuilt and the app is told the lens could not be pinned down.

Better than any of that: when the video file itself records the lens (iPhone videos do), that is the
referee. If either model is unsteady or more than OFF away from it, both are rebuilt with the lens from
the file and both stay in use.

The threshold comes from two videos only (22% wobble on a video that failed, 0.5-9% on one that worked),
so it is provisional.

NEEDS THE GPU PC.    python -m willitfit.recon.lens_fix SCENE_DIR      (writes SCENE_DIR/lens.json)
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

import numpy as np

WOBBLE = 0.15
MODELS = {"first": "facebook/map-anything-apache", "second": "facebook/map-anything"}


def _spread(npz):
    k = np.load(npz, allow_pickle=True)["intrinsics"]; fx = k[:, 0, 0]
    return float(np.std(fx) / np.median(fx)), np.median(k, axis=0)


OFF = 0.12      # a model whose lens is further than this from the lens written in the video file is wrong


def _file_lens(sd):
    for rj in (sd.parent / "route.json", sd.parent / "route_single.json"):
        if rj.exists():
            try:
                v = (json.loads(rj.read_text()) or {}).get("lens")
                if v and v.get("fx_fraction"): return v
            except Exception:
                pass
    return None


def _rebuild(sd, frac):
    import torch
    from mapanything.models import MapAnything
    from .run_mapanything import lens_views
    from .try_variants import _save
    files = sorted(str(p) for p in (sd / "frames").glob("*.jpg"))
    for n, model_id in MODELS.items():
        tmp = sd / f"fixed_{n}"
        model = MapAnything.from_pretrained(model_id).to("cuda"); views = lens_views(files, frac)
        preds = model.infer(views, memory_efficient_inference=True, use_amp=True, amp_dtype="bf16", apply_mask=True, mask_edges=True, apply_confidence_mask=False, confidence_percentile=10)
        _save(preds, files, tmp, model_id, {"lens_given_fraction": float(frac)}); del model, preds; torch.cuda.empty_cache()


def fix(scene, force=False):
    sd = Path(scene); paths = {"first": sd / "scene.npz", "second": sd / "alt" / "scene.npz"}
    if not paths["first"].exists() or not paths["second"].exists(): return None
    if (sd / "lens.json").exists() and not force: return json.loads((sd / "lens.json").read_text())
    orig = {n: (p.with_name("scene_before_lens_fix.npz") if p.with_name("scene_before_lens_fix.npz").exists() else p) for n, p in paths.items()}
    sp, K = {}, {}
    for n, p in orig.items(): sp[n], K[n] = _spread(p)
    info = {"wobble_pct": {n: round(v * 100, 1) for n, v in sp.items()}, "fixed": False, "main_model": MODELS["first"], "second_unsteady": False, "both_unsteady": False}
    bad = [n for n in sp if sp[n] > WOBBLE]
    meta = _file_lens(sd); Ks = None; steady = "first"; drop_second = False
    if meta:                                             # the lens written in the video file is the referee
        short = min(np.load(paths["first"], allow_pickle=True)["images"].shape[1:3]); expect = meta["fx_fraction"] * short
        off = {n: float(K[n][0, 0]) / expect - 1 for n in K}
        info.update(lens_in_file=meta.get("text"), equivalent_mm=meta.get("equivalent_mm"), off_from_file_pct={n: round(v * 100, 1) for n, v in off.items()})
        if bad or any(abs(v) > OFF for v in off.values()):
            Ks = float(meta["fx_fraction"]); info["lens_from"] = "the video file"
            if len(bad) == 1:      # a model that could not hold the lens steady on its own stays out of the verdict even when told the lens
                steady = "second" if bad[0] == "first" else "first"; drop_second = True
    elif len(bad) == 2:
        info["both_unsteady"] = True
    elif len(bad) == 1:
        steady = "second" if bad[0] == "first" else "first"; drop_second = True; info["lens_from"] = MODELS[steady]
        Ks = float(K[steady][0, 0]) / min(np.load(paths["first"], allow_pickle=True)["images"].shape[1:3])
    if Ks is not None:
        _rebuild(sd, Ks)
        other = "second" if steady == "first" else "first"
        for dst in paths.values():
            keep = dst.with_name("scene_before_lens_fix.npz")
            if dst.exists() and not keep.exists(): os.replace(dst, keep)
        shutil.copyfile(sd / f"fixed_{steady}" / "scene.npz", paths["first"])
        shutil.copyfile(sd / f"fixed_{other}" / "scene.npz", paths["second"])
        for f in (sd / "auto_scale.json", sd / "alt" / "auto_scale.json"):
            if f.exists(): f.unlink()            # sizes must be worked out again from the rebuilt scenes
        info.update(fixed=True, main_model=MODELS[steady], second_unsteady=drop_second)
        short = min(np.load(paths["first"], allow_pickle=True)["images"].shape[1:3])
        info["lens_after_pct_of_given"] = {n: round(float(_spread(p)[1][0, 0]) / (Ks * short) * 100, 1) for n, p in paths.items()}      # 100 = the model kept the lens it was told
    (sd / "lens.json").write_text(json.dumps(info, indent=1))
    # enforce_lens.scene(sd) can force the geometry to obey the file's lens. Tried on the corridor video (6 Dec):
    # no gain on the test set and the size cues became less consistent, so it is NOT part of the pipeline.
    return info


if __name__ == "__main__":
    print(json.dumps(fix(sys.argv[1], force="--force" in sys.argv)))
