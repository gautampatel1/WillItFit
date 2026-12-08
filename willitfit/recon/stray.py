"""Recordings made with the Stray Scanner iPhone app: every video frame comes with the phone's own depth
measurement (LiDAR), so the reconstruction can be checked, and later trained, frame by frame with nothing to line up.

A recording is a folder holding  rgb.mp4, depth/000000.png (or .npy; millimetres, 256 x 192), confidence/000000.png
(0, 1, 2; 2 = sure), camera_matrix.csv (3 x 3, for the rgb frame size) and odometry.csv (camera position per frame).

    python -m willitfit.recon.stray import  RAW_DIR  OUT_DIR     pick frames, save them upright with their depth (OUT_DIR/part*/)
    python -m willitfit.recon.stray score   OUT_DIR              after reconstruction: compare model depth with phone depth
    python -m willitfit.recon.stray all                          every folder in data/stray_raw -> data/stray, reconstruct, score  (NEEDS THE GPU PC)

Import checked by eye on two real recordings (7 Dec): frames come out upright and the depth lines up with them.
`import` saves check.jpg, a strip of frames beside their depth pictures, for that check.
"""
from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

PART = 60          # frames per reconstruction, as in the app's own upload job
RATE = 2.0         # frames kept per second of video
MAX_RANGE_CM = 450 # the phone's depth sensor is not trusted beyond this


def _depth(folder, i):
    for ext in ("png", "npy"):
        f = folder / "depth" / f"{i:06d}.{ext}"
        if f.exists():
            d = np.load(f) if ext == "npy" else cv2.imread(str(f), cv2.IMREAD_UNCHANGED)
            return None if d is None else d.astype(np.float32) / 10.0            # millimetres -> centimetres
    return None


def _quarter_turns(q):
    """How many quarter turns make the picture upright, from the phone's own sense of gravity.
    Assumes the app's convention: world Y is up; camera X runs along the picture's width, camera Y up the picture."""
    x, y, z, w = q
    R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    up_in_cam = R.T @ np.array([0, 1.0, 0])            # where "up" points, seen from the camera
    ax, ay = up_in_cam[0], up_in_cam[1]
    if abs(ay) >= abs(ax): return 0 if ay > 0 else 2
    return 1 if ax > 0 else 3                          # np.rot90 count (counter-clockwise)


def import_one(raw, out):
    raw, out = Path(raw), Path(out); out.mkdir(parents=True, exist_ok=True)
    K = np.loadtxt(raw / "camera_matrix.csv", delimiter=","); rows = list(csv.DictReader(open(raw / "odometry.csv")))
    rows = [{k.strip(): v for k, v in r.items()} for r in rows]
    cap = cv2.VideoCapture(str(raw / "rgb.mp4")); fps = cap.get(cv2.CAP_PROP_FPS) or 30.0; n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)); W, H = int(cap.get(3)), int(cap.get(4))
    step = max(1, int(round(fps / RATE))); want = list(range(0, n, step)); mid = rows[min(len(rows) - 1, n // 2)]
    k = _quarter_turns([float(mid[a]) for a in ("qx", "qy", "qz", "qw")]) if all(a in mid for a in ("qx", "qy", "qz", "qw")) else 0
    kept, tiles, i = [], [], 0
    while True:
        ok, f = cap.read()
        if not ok: break
        if i in want:
            d = _depth(raw, i); c = cv2.imread(str(raw / "confidence" / f"{i:06d}.png"), cv2.IMREAD_UNCHANGED)
            if d is not None and cv2.Laplacian(cv2.cvtColor(cv2.resize(f, (320, 240)), cv2.COLOR_BGR2GRAY), cv2.CV_64F).var() > 20:
                kept.append((i, np.rot90(f, k).copy(), np.rot90(d, k).copy(), None if c is None else np.rot90(c, k).copy()))
        i += 1
    info = {"raw": str(raw), "video_size": [W, H], "fps": fps, "frames_in_video": n, "kept": len(kept), "quarter_turns": k, "camera_matrix": K.tolist(), "parts": []}
    for p in range(0, max(1, len(kept)), PART - 10):                    # ten frames shared between neighbours, as in the app
        chunk = kept[p:p + PART]
        if len(chunk) < 8: break
        pd = out / f"part{len(info['parts'])}"; (pd / "frames").mkdir(parents=True, exist_ok=True); names = []
        for idx, f, d, c in chunk:
            nm = f"f_{idx:06d}.jpg"; cv2.imwrite(str(pd / "frames" / nm), f, [cv2.IMWRITE_JPEG_QUALITY, 92]); names.append(nm)
        np.savez_compressed(pd / "phone_depth.npz", names=np.array(names), depth_cm=np.stack([d for _, _, d, _ in chunk]),
                            confidence=np.stack([c if c is not None else np.full(chunk[0][2].shape, 2, np.uint8) for _, _, _, c in chunk]))
        info["parts"].append(pd.name)
        if p + PART >= len(kept): break
    for idx, f, d, c in kept[:: max(1, len(kept) // 6)][:6]:
        a = cv2.resize(f, (240, int(240 * f.shape[0] / f.shape[1]))); dd = cv2.applyColorMap(np.clip(d / MAX_RANGE_CM * 255, 0, 255).astype(np.uint8), cv2.COLORMAP_TURBO)
        tiles.append(cv2.vconcat([a, cv2.resize(dd, (a.shape[1], a.shape[0]))]))
    if tiles: cv2.imwrite(str(out / "check.jpg"), cv2.hconcat(tiles))
    (out / "import.json").write_text(json.dumps(info, indent=1)); return info


def score_part(pd, scale=1.0):
    """Model depth against phone depth, frame by frame. Returns per-frame size ratio and shape error."""
    pd = Path(pd); s = np.load(pd / "scene.npz", allow_pickle=True); L = np.load(pd / "phone_depth.npz", allow_pickle=True)
    names = [str(Path(str(x)).name) for x in s["names"]]; lab = {str(n): i for i, n in enumerate(L["names"])}; rows = []
    for v, nm in enumerate(names):
        if nm not in lab: continue
        T = s["poses"][v]; P = s["pts3d"][v].astype(np.float64) * scale; z = ((P - T[:3, 3] * scale) @ T[:3, :3])[..., 2]      # model depth along the camera's forward axis, cm
        d = cv2.resize(L["depth_cm"][lab[nm]], (z.shape[1], z.shape[0]), interpolation=cv2.INTER_NEAREST); c = cv2.resize(L["confidence"][lab[nm]], (z.shape[1], z.shape[0]), interpolation=cv2.INTER_NEAREST)
        ok = s["valid"][v] & (c >= 2) & (d > 20) & (d < MAX_RANGE_CM) & (z > 1)
        if ok.sum() < 2000: continue
        r = float(np.median(z[ok] / d[ok])); e = np.abs(z[ok] / r - d[ok])
        rows.append({"frame": nm, "size_ratio": round(r, 4), "shape_median_cm": round(float(np.median(e)), 2), "shape_p90_cm": round(float(np.percentile(e, 90)), 2),
                     "asis_median_cm": round(float(np.median(np.abs(z[ok] - d[ok]))), 2), "rel_err_pct": round(float(np.median(e / d[ok])) * 100, 2), "pixels": int(ok.sum())})
    if not rows: return {"frames": 0}
    g = lambda k: [x[k] for x in rows]
    return {"frames": len(rows), "size_ratio_median": round(float(np.median(g("size_ratio"))), 4), "size_ratio_spread_pct": round(float(np.std(g("size_ratio")) / np.median(g("size_ratio"))) * 100, 2),
            "shape_median_cm": round(float(np.median(g("shape_median_cm"))), 2), "shape_p90_cm": round(float(np.median(g("shape_p90_cm"))), 2),
            "asis_median_cm": round(float(np.median(g("asis_median_cm"))), 2), "rel_err_pct": round(float(np.median(g("rel_err_pct"))), 2), "per_frame": rows}


def run_all(raw_root="data/stray_raw", out_root="data/stray"):
    res = {}
    for raw in sorted(v.parent for v in Path(raw_root).rglob("rgb.mp4")):      # the export may sit one folder down
        out = Path(out_root) / raw.relative_to(raw_root).parts[0]
        info = json.loads((out / "import.json").read_text()) if (out / "import.json").exists() else import_one(raw, out); print(out.name, "kept", info["kept"], "frames,", len(info["parts"]), "part(s)", flush=True)
        for part in info["parts"]:
            pd = out / part
            for dst, extra in ((pd, []), (pd / "alt", ["--model", "facebook/map-anything"])):
                if not (dst / "scene.npz").exists(): subprocess.run([sys.executable, "-m", "willitfit.recon.run_mapanything", str(pd / "frames"), str(dst)] + extra, capture_output=True, text=True)
            for model, dst in (("first", pd), ("second", pd / "alt")):
                if not (dst / "scene.npz").exists(): continue
                if model == "second" and not (dst / "phone_depth.npz").exists(): (dst / "phone_depth.npz").write_bytes((pd / "phone_depth.npz").read_bytes())
                r = score_part(dst); res[f"{out.name}/{part}/{model}"] = r; print(out.name, part, model, {k: v for k, v in r.items() if k != "per_frame"}, flush=True)
    Path("data/eval").mkdir(parents=True, exist_ok=True); Path("data/eval/stray.json").write_text(json.dumps(res, indent=1)); Path("data/eval/stray_finished.txt").write_text("done"); return res


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "import": print(json.dumps(import_one(a[1], a[2]), indent=1))
    elif a and a[0] == "score": print(json.dumps({k: v for k, v in score_part(a[1]).items() if k != "per_frame"}, indent=1))
    else: run_all()
