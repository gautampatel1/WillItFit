"""Pick sharp, evenly spaced keyframes from a phone video.

The video is split into `n` equal time chunks and the sharpest frame (variance of the
Laplacian) in each chunk is kept, so walking pauses and motion blur do not dominate.

Usage:
    python -m willitfit.recon.frames VIDEO.mp4 OUT_DIR --n 60
"""

from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np


def sharpness(gray: np.ndarray) -> float:
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def extract_keyframes(video: str, out_dir: str, n: int = 60, max_side: int = 1280) -> list:
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise FileNotFoundError(video)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if total <= 0:
        raise ValueError(f"Could not read frame count from {video}")
    edges = np.linspace(0, total, n + 1).astype(int)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    best = {}  # chunk -> (score, frame)
    idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        chunk = int(np.searchsorted(edges, idx, side="right") - 1)
        chunk = min(chunk, n - 1)
        small = cv2.resize(frame, None, fx=0.25, fy=0.25)
        score = sharpness(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY))
        if chunk not in best or score > best[chunk][0]:
            best[chunk] = (score, frame, idx)
        idx += 1
    cap.release()

    written = []
    for chunk in sorted(best):
        _, frame, fidx = best[chunk]
        h, w = frame.shape[:2]
        s = min(1.0, max_side / max(h, w))
        if s < 1.0:
            frame = cv2.resize(frame, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
        name = out / f"frame_{chunk:03d}_src{fidx:06d}.jpg"
        cv2.imwrite(str(name), frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
        written.append(str(name))
    return written


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("out_dir")
    ap.add_argument("--n", type=int, default=60, help="number of keyframes (default 60)")
    ap.add_argument("--max-side", type=int, default=1280)
    a = ap.parse_args()
    files = extract_keyframes(a.video, a.out_dir, a.n, a.max_side)
    print(f"Wrote {len(files)} keyframes to {a.out_dir}")


if __name__ == "__main__":
    main()
