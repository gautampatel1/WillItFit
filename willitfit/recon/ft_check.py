"""Do the fine-tuned heads help or hurt on the videos the app is judged on? NEEDS THE GPU PC.
Rebuilds the test-set videos with the fine-tuned heads into data/ft/NAME and scores them the same way as the
fixed test set, next to the untouched model's numbers.      python -m willitfit.recon.ft_check   -> data/eval/ft_check.json
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

CASES = [  # name, frames, untouched scene, door to pick, truth
    ("walk1", "data/walk1/frames", "walk1", "last", {"dresser": 4.9, "test box": -0.2}, 72.5, "0.5x lens, clean walk-through"),
    ("walk_8602", "data/uploads/walk_8602/sec0/frames", "uploads/walk_8602/sec0", "first", {"dresser": 4.9, "test box": -0.2}, 72.5, "1x lens"),
]
ITEMS = {"dresser": [160, 50, 96], "test box": [180, 60, 100]}


def lens(scene_npz):
    z = np.load(scene_npz, allow_pickle=True); fx = z["intrinsics"][:, 0, 0]; return round(float(np.median(fx)) / min(z["images"].shape[1:3]), 3), round(float(fx.std() / fx.mean()) * 100, 1)


def main():
    from . import eval_set as ev
    tag = sys.argv[1] if len(sys.argv) > 1 else "heads_ft"; res = {}
    for name, frames, base, pick, truth, width, note in CASES:
        out = Path("data/ft") / tag / name
        if not (out / "scene.npz").exists():
            q = subprocess.run([sys.executable, "-m", "willitfit.recon.run_mapanything", frames, str(out), "--head-weights", f"data/models/{tag}.pt"], capture_output=True, text=True)
            if not (out / "scene.npz").exists(): res[name] = {"error": q.stderr[-400:]}; continue
        for f in (out / "auto_scale.json",):
            if f.exists(): f.unlink()
        row = {"note": note}
        for label, sid in (("untouched", base), ("fine_tuned", f"ft/{tag}/{name}")):
            c = ev._door_case({"scene": sid, "pick": pick, "truth_room_to_spare_cm": truth, "truth_width_cm": width}, ITEMS)["main"]
            try: c["lens_fraction"], c["lens_wobble_pct"] = lens(Path("data") / sid / "scene.npz")
            except Exception: pass
            row[label] = c
        res[name] = row; print(name, json.dumps(row, default=float)[:900], flush=True)
        Path(f"data/eval/ft_check_{tag}.json").write_text(json.dumps(res, indent=1, default=float))
    Path(f"data/eval/ft_check_done_{tag}.txt").write_text("done")


if __name__ == "__main__":
    main()
