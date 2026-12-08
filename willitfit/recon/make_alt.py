"""Give every video scene on this PC its second reconstruction (<scene>/alt/scene.npz), made with the
second model from the very same frames. The app then cross-checks every verdict between the two.
NEEDS THE GPU PC.    python -m willitfit.recon.make_alt
"""
from __future__ import annotations

from pathlib import Path

from .run_mapanything import run

ALT_MODEL = "facebook/map-anything"
DATA = Path("data")
SKIP = {"alt", "variants", "arkitscenes", "S02", "S02r2", "H01", "auto", "lidar", "lidar_preview"}


def main():
    todo = []
    for f in sorted(DATA.rglob("scene.npz")):
        d = f.parent
        if SKIP & set(d.relative_to(DATA).parts): continue
        fr = d / "frames"
        if fr.is_dir() and any(fr.glob("*.jpg")) and not (d / "alt" / "scene.npz").exists(): todo.append(d)
    print(f"{len(todo)} scenes need a second reconstruction")
    for d in todo:
        print("===", d, flush=True)
        try: run(str(d / "frames"), str(d / "alt"), ALT_MODEL)
        except Exception as e: print("FAILED", d, e, flush=True)
    print("done")


if __name__ == "__main__":
    main()
