"""Fast look at a video BEFORE the slow 3D rebuild: is it the kind of video the pipeline can use?
Takes a second or two on the processor. Writes OUT_DIR/precheck.json with plain-language notes.

    python -m willitfit.recon.precheck UPLOAD_DIR

The limits come from six of our own videos (one that works well, five that do not), so they are provisional:
a note here is advice on how to film, not a verdict.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np


def measure(files, limit=160):
    files = sorted(files); step = max(1, len(files) // limit); files = files[::step]
    sharp, bright, corners, flow, prev = [], [], [], [], None
    for f in files:
        g = cv2.imread(str(f), 0)
        if g is None: continue
        h, w = g.shape; g = cv2.resize(g, (240, int(240 * h / w)))
        sharp.append(cv2.Laplacian(g, cv2.CV_64F).var()); bright.append(g.mean())
        c = cv2.goodFeaturesToTrack(g, 200, 0.02, 6); corners.append(0 if c is None else len(c))
        if prev is not None and prev.shape == g.shape:
            fl = cv2.calcOpticalFlowFarneback(prev, g, None, 0.5, 3, 21, 3, 5, 1.1, 0); flow.append(np.median(np.linalg.norm(fl, axis=2)) / g.shape[1] * 100 / step)
        prev = g
    a = np.asarray
    return {"frames": len(files), "sharp": float(np.median(sharp)) if sharp else 0, "bright": float(np.median(bright)) if bright else 0,
            "blank": float(np.mean(a(corners) < 25)) if corners else 0, "still": float(np.mean(a(flow) < 0.3)) if flow else 0,
            "fast": float(np.mean(a(flow) > 8)) if flow else 0, "flow": float(np.median(flow)) if flow else 0}


def notes(m, lens=None, seconds=None):
    out = []
    if not m.get("frames"): return out
    if lens and lens.get("kind") in ("normal", "zoom"):
        out.append(f"Filmed on the phone's {'normal (1x)' if lens['kind'] == 'normal' else 'zoom'} lens. The wide lens (0.5x) shows the floor and both walls in every frame and has given clearly better results.")
    if lens is None:
        out.append("The video file does not say which lens was used, so the lens has to be estimated, which is less reliable. Videos straight from an iPhone camera carry it; videos sent through a chat application often lose it.")
    if seconds is not None and seconds < 8: out.append("The video is under 8 seconds. Walk the whole way the item will travel.")
    if m["bright"] < 45: out.append("The video is dark. Turn the lights on; dark frames give a poor 3D rebuild.")
    if m["sharp"] < 120: out.append("Most frames are blurred. Walk more slowly and hold the phone steady.")
    if m["blank"] > 0.15: out.append(f"About {m['blank'] * 100:.0f}% of the frames show a blank surface with nothing to hold on to. Keep the floor and a wall edge or doorway in view.")
    if m["still"] > 0.5: out.append("The camera stands still for more than half of the video. Keep walking along the route.")
    if m["fast"] > 0.1 or m["flow"] > 5: out.append("The view changes very quickly between frames. Walk and turn more slowly.")
    return out


def run(upload_dir):
    d = Path(upload_dir); files = sorted((d / "all_frames").glob("*.jpg")) or sorted(d.glob("sec*/frames/*.jpg"))
    rj = next((f for f in (d / "route.json", d / "route_single.json") if f.exists()), None); r = json.loads(rj.read_text()) if rj else {}
    m = measure(files); secs = r.get("slots", len(files)) / r["rate"] if r.get("rate") else None
    res = {"measured": {k: round(v, 2) for k, v in m.items()}, "lens": r.get("lens"), "notes": notes(m, r.get("lens"), secs)}
    (d / "precheck.json").write_text(json.dumps(res, indent=1)); return res


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1]), indent=1))
