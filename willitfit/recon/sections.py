"""Long walk-throughs: cut a video into overlapping sections that are rebuilt one by one.

One reconstruction holds about 60 frames, enough for roughly 30 seconds of walking.
A longer route (parking to bedroom) is sampled at a steady rate and split into sections
of `n` frames that share `overlap` frames with their neighbour. The shared frames let us
carry real-world size from a section that has a door to one that does not.

    python -m willitfit.recon.sections VIDEO OUT_DIR [--rate 2 --n 60 --overlap 10]

Writes OUT_DIR/sec0/frames, sec1/frames, ... and OUT_DIR/route.json.
"""
from __future__ import annotations
import argparse, json, shutil
from pathlib import Path
import cv2
import numpy as np
from .frames import sharpness


def sample(video, out_dir, rate=2.0, max_side=1280, single_if_under=36.0, n=60):
    """Sharpest frame per time slot, streamed to disk. Returns list of slot files."""
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened(): raise FileNotFoundError(video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)); dur = total / fps if total > 0 else 0
    if 0 < dur <= single_if_under: rate = n / dur          # short video: spread the n frames over all of it
    out = Path(out_dir) / "all_frames"; out.mkdir(parents=True, exist_ok=True)
    files, cur, best, idx = [], 0, None, 0

    def flush():
        if best is None: return
        f = best[1]; h, w = f.shape[:2]; s = min(1.0, max_side / max(h, w))
        if s < 1.0: f = cv2.resize(f, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
        name = out / f"slot_{len(files):05d}.jpg"; cv2.imwrite(str(name), f, [cv2.IMWRITE_JPEG_QUALITY, 95]); files.append(str(name))

    while True:
        ok, frame = cap.read()
        if not ok: break
        slot = int(idx / fps * rate)
        if slot != cur:
            flush(); cur, best = slot, None
        sc = sharpness(cv2.cvtColor(cv2.resize(frame, None, fx=0.25, fy=0.25), cv2.COLOR_BGR2GRAY))
        if best is None or sc > best[0]: best = (sc, frame)
        idx += 1
    flush(); cap.release()
    return files, rate


def split(files, out_dir, n=60, overlap=10):
    N = len(files); out = Path(out_dir)
    if N <= n: starts = [0]
    else:
        step = n - overlap; starts = list(range(0, N - n, step)) + [N - n]
        starts = sorted(set(starts))
    secs = []
    for k, a in enumerate(starts):
        d = out / f"sec{k}" / "frames"; d.mkdir(parents=True, exist_ok=True)
        slots = list(range(a, min(a + n, N)))
        for i, s in enumerate(slots): shutil.copyfile(files[s], d / f"frame_{i:03d}.jpg")
        secs.append({"name": f"sec{k}", "slots": slots})
    return secs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video"); ap.add_argument("out_dir")
    ap.add_argument("--rate", type=float, default=2.0); ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--overlap", type=int, default=10); ap.add_argument("--single-if-under", type=float, default=36.0)
    a = ap.parse_args()
    files, rate = sample(a.video, a.out_dir, a.rate, single_if_under=a.single_if_under, n=a.n)
    secs = split(files, a.out_dir, a.n, a.overlap)
    from .video_meta import lens
    json.dump({"rate": rate, "n": a.n, "overlap": a.overlap, "slots": len(files), "sections": secs, "lens": lens(a.video)},
              open(Path(a.out_dir) / "route.json", "w"), indent=1)
    print(f"{len(files)} frames at {rate:.2f} per second -> {len(secs)} section(s)")


if __name__ == "__main__":
    main()
