"""Try the lens-based depth correction on the app's own test videos, before and after.   python -m willitfit.recon.lens_depth_run
Writes data/eval/lens_depth_run.json. Corrected scenes go to data/lensfix/ (the app's own scenes are not touched)."""
import json
import shutil
from pathlib import Path

import numpy as np

from . import lens_depth as ld

D = Path("data"); OUT = D / "lensfix"
ITEMS = {"dresser": [160, 50, 96], "test box": [180, 60, 100]}; SOFA = [116.8, 88.9, 99.1]


def prep(src, name, frac):
    """Make data/lensfix/NAME_before (the reconstruction as the model made it) and NAME_after (corrected)."""
    b, a = OUT / f"{name}_before", OUT / f"{name}_after"; b.mkdir(parents=True, exist_ok=True); a.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, b / "scene.npz"); info = ld.correct(src, a / "scene.npz", frac)
    if not info["changed"]: shutil.copyfile(src, a / "scene.npz")
    for d in (a, b):
        for f in ("auto_scale.json", "scale.json"):
            if (d / f).exists(): (d / f).unlink()
    return info


def main():
    from .. import app_video as av
    from . import eval_set as ev
    res = {}
    # 1. IMG_8602 (1x lens, file says 25 mm -> 1.357), commercial-safe model's own reconstruction, which guessed the lens badly
    src = D / "uploads/walk_8602/sec0/scene_before_lens_fix.npz"
    if src.exists():
        info = prep(src, "walk_8602_first", 1.357); row = {"correction": info}
        for lab in ("before", "after"):
            row[lab] = ev._door_case({"scene": f"lensfix/walk_8602_first_{lab}", "pick": "first", "truth_room_to_spare_cm": {"dresser": 4.9, "test box": -0.2}, "truth_width_cm": 72.5}, ITEMS)["main"]
        res["IMG_8602, commercial-safe model"] = row; print(json.dumps(row, default=float)[:1200], flush=True)
    # 2. the corridor video of the sofa trial (0.5x lens zoomed a little, file says 17 mm -> 0.877), both models, three sections
    for model, rel in (("commercial-safe", "scene_before_lens_fix.npz"), ("research", "alt/scene_before_lens_fix.npz")):
        for sec in ("sec0", "sec1", "sec2"):
            src = D / "uploads/edge_8607" / sec / rel
            if not src.exists(): continue
            name = f"corridor_{model}_{sec}"; info = prep(src, name, 0.877); row = {"correction": info}
            for lab in ("before", "after"):
                try:
                    c = av.check(f"lensfix/{name}_{lab}", SOFA, "Single sofa", True)
                    row[lab] = {"verdict": c["verdict"], "room_to_spare_cm": c["margin"], "size_used": c["scale"], "size_from": c["scale_info"]["method"], "doorways": [(q["at_m"], q["width"]) for q in c.get("door_list") or []],
                                "warnings": [w[:70] for w in c.get("capture_warnings") or []]}
                except Exception as e:
                    row[lab] = {"error": f"{type(e).__name__}: {e}"}
            res[f"corridor, {model} model, {sec}"] = row; print(name, json.dumps(row, default=float)[:900], flush=True)
            Path("data/eval/lens_depth_run.json").write_text(json.dumps(res, indent=1, default=float))
    Path("data/eval/lens_depth_run.json").write_text(json.dumps(res, indent=1, default=float)); Path("data/eval/lens_depth_run_done.txt").write_text("done")


if __name__ == "__main__":
    main()
