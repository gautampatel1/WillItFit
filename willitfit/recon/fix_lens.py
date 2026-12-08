"""When the two reconstructions disagree about the camera lens, rebuild the first one being TOLD the lens the
steadier model found, then score the doorways again. NEEDS THE GPU PC.   python -m willitfit.recon.fix_lens SCENE_DIR
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np


def main(scene):
    import torch
    from mapanything.models import MapAnything
    from mapanything.utils.image import load_images
    from .try_variants import _save, _np
    from . import auto_scale as au, scene_planner as sp, tour_rooms as tr
    sd = Path(scene); out = {}
    Ks = {n: np.load(p, allow_pickle=True)["intrinsics"] for n, p in (("first", sd / "scene.npz"), ("second", sd / "alt" / "scene.npz"))}
    spread = {n: float(np.std(k[:, 0, 0]) / np.median(k[:, 0, 0])) for n, k in Ks.items()}
    steady = min(spread, key=spread.get); K = np.median(Ks[steady], axis=0); out["lens_from"] = steady; out["lens_spread_pct"] = {n: round(v * 100, 1) for n, v in spread.items()}
    files = sorted(str(p) for p in (sd / "frames").glob("*.jpg"))
    for name, model_id in (("fixed_first", "facebook/map-anything-apache"), ("fixed_second", "facebook/map-anything")):
        dst = sd / name
        if not (dst / "scene.npz").exists():
            model = MapAnything.from_pretrained(model_id).to("cuda"); views = load_images(files)
            for v in views: v["intrinsics"] = torch.tensor(K, dtype=torch.float32)[None]
            preds = model.infer(views, memory_efficient_inference=True, use_amp=True, amp_dtype="bf16", apply_mask=True, mask_edges=True, apply_confidence_mask=False, confidence_percentile=10)
            _save(preds, files, dst, model_id, {"lens_given": K.tolist()}); del model, preds; torch.cuda.empty_cache()
    for name in ("", "alt", "fixed_first", "fixed_second"):
        d = sd / name if name else sd
        try:
            r = au.estimate(str(d)); sc = r["scale"]; m = sp.build_map(str(d), scale=sc); marks = sp.landmarks(m, m["cam"])
            L = float(np.linalg.norm(np.diff(m["cam"], axis=0), axis=1).sum() * m["res"]) / 100
            row = {"scale": round(sc, 3), "phone_cm": round(r["camera_height_raw"] * sc), "ceiling_cm": round(r["ceiling_raw"] * sc), "route_m": round(L, 1), "warnings": sp.capture_warnings(m), "doors": []}
            for q in [q for q in marks if q["kind"] == "doorway" and q.get("at_m") is not None]:
                row["doors"].append({"at_m": round(q["at_m"], 1), "width": q["width"], "passage": tr.passage(m, q, {"dresser": [160, 50, 96], "test box": [180, 60, 100]})})
        except Exception as e:
            row = {"error": f"{type(e).__name__}: {e}"}
        out[name or "first"] = row; print(name or "first", json.dumps(row, default=float)[:900], flush=True)
        (sd / "fix_lens.json").write_text(json.dumps(out, indent=1, default=float))
    (sd / "fix_lens_finished.txt").write_text("FINISHED")


if __name__ == "__main__":
    main(sys.argv[1])
