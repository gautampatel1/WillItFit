"""Does telling the model the true lens fix its depth? Tested where both the true lens and the true depth are known:
the Stray Scanner recordings. Rebuilds each part with the lens from camera_matrix.csv and scores it against the
phone's depth, next to the earlier rebuild where the model guessed the lens.     python -m willitfit.recon.lens_test Room Bedroom
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

from . import stray


def main():
    res = {}
    for rec in sys.argv[1:]:
        info = json.loads((Path("data/stray") / rec / "import.json").read_text()); K = np.array(info["camera_matrix"]); frac = float(K[0, 0]) / min(info["video_size"])
        for part in info["parts"]:
            pd = Path("data/stray") / rec / part; dst = pd / "withlens"
            if not (dst / "scene.npz").exists(): subprocess.run([sys.executable, "-m", "willitfit.recon.run_mapanything", str(pd / "frames"), str(dst), "--fx-fraction", str(frac)], capture_output=True, text=True)
            if not (dst / "scene.npz").exists(): continue
            (dst / "phone_depth.npz").write_bytes((pd / "phone_depth.npz").read_bytes())
            row = {}
            for lab, d in (("lens_guessed", pd), ("lens_given", dst)):
                r = stray.score_part(d); z = np.load(d / "scene.npz", allow_pickle=True); fx = z["intrinsics"][:, 0, 0]
                row[lab] = {k: r.get(k) for k in ("frames", "size_ratio_median", "size_ratio_spread_pct", "shape_median_cm", "asis_median_cm")}; row[lab]["model_lens"] = round(float(np.median(fx)) / min(z["images"].shape[1:3]), 3)
            row["true_lens"] = round(frac, 3); res[f"{rec}/{part}"] = row; print(rec, part, json.dumps(row), flush=True)
            Path("data/eval/lens_test.json").write_text(json.dumps(res, indent=1))
    Path("data/eval/lens_test_done.txt").write_text("done")


if __name__ == "__main__":
    main()
