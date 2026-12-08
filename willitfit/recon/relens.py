"""Re-do videos that were processed before the lens was read from the video file. NEEDS THE GPU PC.

    python -m willitfit.recon.relens NAME=VIDEO [NAME=VIDEO ...]       (NAME is the folder under data/uploads)

For each: reads the lens from the video file, records it, rebuilds both reconstructions with that lens where
either model had it wrong, and runs the quick pre-check. Then scores the fixed test set (eval_set).
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from . import precheck, video_meta


def main():
    for arg in sys.argv[1:]:
        name, video = arg.split("=", 1); d = Path("data/uploads") / name
        rj = next((f for f in (d / "route.json", d / "route_single.json") if f.exists()), None)
        if rj is None: print(name, "no such upload", flush=True); continue
        r = json.loads(rj.read_text()); r["lens"] = video_meta.lens(video); rj.write_text(json.dumps(r, indent=1)); print(name, "lens in file:", r["lens"], flush=True)
        try: print(name, "pre-check:", precheck.run(d)["notes"], flush=True)
        except Exception as e: print(name, "pre-check failed", e, flush=True)
        if not r["lens"]: continue
        for x in r["sections"]:
            q = subprocess.run([sys.executable, "-m", "willitfit.recon.lens_fix", str(d / x["name"]), "--force"], capture_output=True, text=True)
            print(name, x["name"], q.stdout.strip()[-500:], q.stderr.strip()[-300:], flush=True)
    from . import eval_set
    eval_set.main()


if __name__ == "__main__":
    main()
