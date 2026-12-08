"""Run videos through the whole pipeline exactly as an upload would be, then check a few items and save a report.
NEEDS THE GPU PC.    python -m willitfit.recon.try_videos NAME=VIDEO [NAME=VIDEO ...]
Each video becomes data/uploads/NAME (so it also shows up in the app). Report: data/uploads/NAME/report/.
"""
from __future__ import annotations

import base64
import json
import subprocess
import sys
import time
from pathlib import Path

ALT_MODEL = "facebook/map-anything"
ITEMS = json.loads(__import__("os").environ["WIF_ITEMS"]) if __import__("os").environ.get("WIF_ITEMS") else {"Dresser 160x50x96": [160, 50, 96], "Test box 180x60x100": [180, 60, 100], "KIVIK sofa 227x95x83": [227, 95, 83]}


def prepare(name, video):
    d = Path("data/uploads") / name; d.mkdir(parents=True, exist_ok=True)
    if not (d / "route.json").exists() and not (d / "route_single.json").exists():
        r = subprocess.run([sys.executable, "-m", "willitfit.recon.sections", str(video), str(d)], capture_output=True, text=True)
        print(r.stdout[-600:], r.stderr[-600:], flush=True)
    rj = d / "route.json" if (d / "route.json").exists() else d / "route_single.json"
    secs = json.loads(rj.read_text())["sections"]
    for x in secs:
        s = d / x["name"]
        for out, extra in ((s, []), (s / "alt", ["--model", ALT_MODEL])):
            if (out / "scene.npz").exists(): continue
            t = time.time(); r = subprocess.run([sys.executable, "-m", "willitfit.recon.run_mapanything", str(s / "frames"), str(out)] + extra, capture_output=True, text=True)
            print(name, x["name"], "second" if extra else "first", "ok" if r.returncode == 0 else "FAILED " + r.stderr[-400:], round(time.time() - t), "s", flush=True)
    for x in secs:        # the camera-lens check, as in the app's own upload job
        r = subprocess.run([sys.executable, "-m", "willitfit.recon.lens_fix", str(d / x["name"])], capture_output=True, text=True); print(name, x["name"], "lens", r.stdout.strip()[-300:], r.stderr.strip()[-200:], flush=True)
    if len(secs) == 1 and (d / "route.json").exists(): (d / "route.json").rename(d / "route_single.json")
    return (f"uploads/{name}/sec0", False) if len(secs) == 1 else (f"uploads/{name}", True)


def report(name, sid, is_route):
    from .. import app_video as av
    rep = Path("data/uploads") / name / "report"; rep.mkdir(parents=True, exist_ok=True); out = {}
    for k, (label, dims) in enumerate(ITEMS.items()):
        t = time.time()
        try:
            c = av.check_route(sid, dims, label, True) if is_route else av.check(sid, dims, label, True)
        except Exception as e:
            out[label] = {"error": f"{type(e).__name__}: {e}"}; print(name, label, "ERROR", e, flush=True); continue
        if k == 0:        # pictures once, for the first item
            if c.get("map_jpg"): (rep / "map.jpg").write_bytes(base64.b64decode(c["map_jpg"]))
            for i, w in enumerate(c.get("walk") or []): (rep / f"walk_{i:02d}.jpg").write_bytes(base64.b64decode(w["jpg"]))
        slim = {q: c.get(q) for q in ("verdict", "p_fit", "margin", "doubt_cm", "limited_by", "capture_warnings", "two_models", "scale", "route_m", "carry", "steps", "sections", "doorways", "lens")}
        slim["scale_from"] = (c.get("scale_info") or {}).get("detail"); slim["reference"] = (c.get("reference") or {}).get("summary")
        slim["spot_at_m"] = (c.get("spot") or {}).get("at_m"); slim["walk_titles"] = [w["title"] + (" *" if w.get("tight") else "") for w in (c.get("walk") or [])]
        slim["seconds"] = round(time.time() - t); out[label] = slim
        print(name, label, slim["verdict"], slim["margin"], slim["two_models"], flush=True)
    (rep / "report.json").write_text(json.dumps(out, indent=1, default=float))


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        name, video = arg.split("=", 1)
        sid, is_route = prepare(name, video)
        report(name, sid, is_route)
    Path("data/uploads/try_videos_finished.txt").write_text("FINISHED")
