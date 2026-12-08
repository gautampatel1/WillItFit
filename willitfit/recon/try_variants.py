"""Try different ways of reconstructing the same frames and score each against known truth.

Runs on the GPU PC:
    python -m willitfit.recon.try_variants run   <variant> [...]     reconstruct every test set with these variants
    python -m willitfit.recon.try_variants score                     score everything that has been reconstructed

Test sets (frames that already exist, with something true to compare against):
    walk1   the clean walk-through. Truth: the bedroom door passage as measured by the depth-sensor scan
            (room to spare for three items carried through it), and door heads at the standard 203 cm,
            which the scan confirms (202-205 cm), as a check on the model's own sense of size.
    p0      the labelled parking video. Truth: two tape-measured gaps between pieces of blue tape.

Results go to data/variants/<set>/<variant>/scene.npz and data/variants/results.json.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import numpy as np

os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
ROOT = Path("data/variants")
SETS = {"walk1": "data/walk1/frames", "p0": "data/S02r2/p0_frames"}
ITEMS = {"trial box": [165, 18, 99], "dresser": [160, 50, 96], "test box": [180, 60, 100]}
SCAN_TRUTH = {}          # filled in from scan_truth.json (made once from the Room 2 scan with the same protocol)


def _np(x):
    return x.detach().float().cpu().numpy() if hasattr(x, "detach") else np.asarray(x)


def _save(preds, files, out, model_id, extra=None, conf_cut=10):
    from .run_mapanything import write_ply
    pts, conf, mask, imgs, K, poses, scales = [], [], [], [], [], [], []
    for p in preds:
        pts.append(_np(p["pts3d"])[0] * 100.0); conf.append(_np(p["conf"])[0]); mask.append(_np(p["mask"])[0][..., 0] > 0.5)
        img = _np(p["img_no_norm"])[0]; imgs.append(np.clip(img * 255 if img.max() <= 1.0 else img, 0, 255).astype(np.uint8))
        K.append(_np(p["intrinsics"])[0]); pose = _np(p["camera_poses"])[0].copy(); pose[:3, 3] *= 100.0; poses.append(pose)
        scales.append(float(_np(p["metric_scaling_factor"]).ravel()[0]) if "metric_scaling_factor" in p else 1.0)
    pts, conf, mask = np.stack(pts).astype(np.float32), np.stack(conf), np.stack(mask)
    thr = np.percentile(conf[mask], conf_cut) if mask.any() and conf_cut > 0 else -np.inf
    valid = mask & (conf >= thr) & np.all(np.isfinite(pts), axis=-1)
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out / "scene.npz", pts3d=pts, valid=valid, conf=conf.astype(np.float16), images=np.stack(imgs), intrinsics=np.stack(K),
                        poses=np.stack(poses), names=np.array([Path(f).name for f in files]), metric_scaling_factor=np.array(scales), model_id=model_id)
    (out / "info.json").write_text(json.dumps(extra or {}))


_MODELS = {}


def _model(model_id):
    import torch
    from mapanything.models import MapAnything
    if model_id not in _MODELS:
        _MODELS.clear(); torch.cuda.empty_cache()
        _MODELS[model_id] = MapAnything.from_pretrained(model_id).to("cuda")
    return _MODELS[model_id]


def reconstruct(frames_dir, out, variant):
    """One variant of the reconstruction. Variants that need no new download:
         base       exactly what the app does now
         sharedk    two passes: the first finds the lens, the second is told the lens is the same in every frame
         mvconf     trust a point by how well the views agree on it, not by the model's own confidence
         fp32       full-precision arithmetic instead of the faster half precision
         noedge / softedge / allconf / conf3   keep more of the points at edges and of the uncertain points
         n90        90 frames instead of 60
       Variant that needs the other checkpoint (non-commercial licence):
         full       the model trained on all 13 datasets (facebook/map-anything)"""
    import torch
    from mapanything.utils.image import load_images
    files = sorted(str(p) for p in Path(frames_dir).glob("*.jpg"))
    if "n90" in variant:          # half as many frames again, taken evenly from the wider pool the 60 were picked from
        pool = sorted(str(p) for p in (Path(frames_dir).parent / "key").glob("*.jpg"))
        if len(pool) < 90: raise RuntimeError("no wider pool of frames for this set")
        files = [pool[i] for i in np.linspace(0, len(pool) - 1, 90).round().astype(int)]
    views = load_images(files)
    model_id = "facebook/map-anything" if variant.startswith("full") else "facebook/map-anything-apache"
    model = _model(model_id); kw = dict(memory_efficient_inference=True, use_amp=True, amp_dtype="bf16", apply_mask=True, mask_edges=True,
                                        apply_confidence_mask=False, confidence_percentile=10)
    if "fp32" in variant: kw.update(amp_dtype="fp32", minibatch_size=1)
    if "mvconf" in variant: kw.update(use_multiview_confidence=True)
    if "noedge" in variant: kw.update(mask_edges=False)                       # keep the points right at the edges of things (door frames)
    if "softedge" in variant: kw.update(edge_depth_threshold=0.08, edge_normal_threshold=15.0)   # drop fewer of them
    conf_cut = 0 if "allconf" in variant else 3 if "conf3" in variant else 10   # how many of the least-certain points to throw away (percent)
    torch.cuda.reset_peak_memory_stats(); t0 = time.time(); extra = {}
    if "sharedk" in variant:
        first = model.infer(views, **kw)
        K = np.median(np.stack([_np(p["intrinsics"])[0] for p in first]), axis=0)
        extra["shared_K"] = K.tolist(); extra["K_spread_pct"] = float(np.std([_np(p["intrinsics"])[0][0, 0] for p in first]) / K[0, 0] * 100)
        del first; torch.cuda.empty_cache()
        views = load_images(files)
        for v in views: v["intrinsics"] = torch.tensor(K, dtype=torch.float32)[None]
    preds = model.infer(views, **kw)
    extra.update(seconds=round(time.time() - t0, 1), peak_gb=round(torch.cuda.max_memory_allocated() / 2**30, 1), variant=variant, model=model_id)
    _save(preds, files, out, model_id, extra, conf_cut); del preds; torch.cuda.empty_cache()
    return extra


# ---------------------------------------------------------------- scoring
def door_passage(m, door_at_cm, items=ITEMS, reach=140.0):
    """Room to spare (cm, before any caution margin) for each item carried through one doorway:
    from `reach` cm before it to `reach` cm after it along the route."""
    from . import scene_planner as sp
    c = np.asarray(m["cam"], float); s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))] * m["res"]
    at = lambda d: np.array([np.interp(np.clip(d, 0, s[-1]), s, c[:, 0]), np.interp(np.clip(d, 0, s[-1]), s, c[:, 1])])  # noqa: E731
    mm = dict(m); mm["endpoints"] = (at(door_at_cm - reach), at(door_at_cm + reach)); mm["carriers"] = True
    out = {}
    for name, dims in items.items():
        try: out[name] = round(float(sp.room_to_spare(mm, dims)[0]), 1)
        except Exception as e: out[name] = None
    return out


def score_walk(scene_dir):
    """The walk-through: the model's own size error, and the bedroom-door passage against the scan."""
    from . import scene_planner as sp, auto_scale
    r = auto_scale.estimate(str(scene_dir)); out = {"auto_scale": r.get("scale"), "doors_found": r.get("n_doors"), "door_spread_pct": (r.get("spread") or 0) * 100}
    if not r.get("scale"): return out
    out["own_size_error_pct"] = round((r["scale"] - 1) * 100, 1)             # how far the model's own metres are from real ones
    m = sp.build_map(str(scene_dir), scale=r["scale"]); marks = sp.landmarks(m, m["cam"])
    doors = sorted([x for x in marks if x["kind"] == "doorway" and x.get("at_m") is not None], key=lambda x: x["at_m"])
    out["doors_on_route"] = [(round(x["at_m"], 1), round(x["width"])) for x in doors]
    if doors:
        last = doors[-1]; out["bedroom_door_at_m"] = round(last["at_m"], 1); out["bedroom_door_width"] = round(last["width"], 1)
        out["passage"] = door_passage(m, last["at_m"] * 100.0)
        truth = SCAN_TRUTH.get("passage") or {}
        errs = [out["passage"][k] - truth[k] for k in ("dresser", "test box") if k in truth and out["passage"].get(k) is not None]   # the two items the door itself limits
        if errs: out["passage_error_cm"] = [round(e, 1) for e in errs]; out["passage_mean_abs_error_cm"] = round(float(np.mean(np.abs(errs))), 1); out["passage_bias_cm"] = round(float(np.mean(errs)), 1)
    try: out["capture_warnings"] = len(sp.capture_warnings(m))
    except Exception: pass
    return out


def score_tapes(scene_dir, truth_file="data/S02r2/p0_truth.json"):
    """The labelled video: gaps between pieces of blue tape, against the tape measure. In the model's own size."""
    import cv2
    T = json.loads(Path(truth_file).read_text()); s = np.load(Path(scene_dir) / "scene.npz", allow_pickle=True)
    im, P, V = s["images"], s["pts3d"], s["valid"]; H, W = im.shape[1:3]; cent = {}
    for k, obs in T["obs"].items():
        got = []
        for v, cx, cy, bw, bh in obs:
            if v >= len(im): continue
            x0, x1 = int((cx - bw) * W), int((cx + bw) * W) + 1; y0, y1 = int((cy - bh) * H), int((cy + bh) * H) + 1
            x0, y0 = max(0, x0), max(0, y0); hsv = cv2.cvtColor(im[v][y0:y1, x0:x1], cv2.COLOR_RGB2HSV)
            sel = (cv2.inRange(hsv, (98, 80, 80), (128, 255, 255)) > 0) & V[v][y0:y1, x0:x1]
            if sel.sum() >= 6: got.append(np.median(P[v][y0:y1, x0:x1][sel], axis=0))
        if got: cent[k] = np.median(np.array(got), axis=0)
    out = {"pairs": {}}; errs = []
    for p in T["pairs"]:
        if p["a"] in cent and p["b"] in cent:
            d = float(np.linalg.norm(cent[p["a"]] - cent[p["b"]])); out["pairs"][p["name"]] = {"video_cm": round(d, 1), "tape_cm": p["tape_cm"], "error_cm": round(d - p["tape_cm"], 1)}
            errs.append(d / p["tape_cm"] - 1)
    if errs: out["tape_mean_abs_error_pct"] = round(float(np.mean(np.abs(errs))) * 100, 1); out["tape_bias_pct"] = round(float(np.mean(errs)) * 100, 1)
    return out


def score_all():
    global SCAN_TRUTH
    f = ROOT / "scan_truth.json"
    if f.exists(): SCAN_TRUTH = json.loads(f.read_text())
    res = {}
    for st in SETS:
        d = ROOT / st
        if not d.exists(): continue
        for v in sorted(p for p in d.iterdir() if (p / "scene.npz").exists()):
            try:
                sc = score_walk(v) if st == "walk1" else score_tapes(v)
                if (v / "info.json").exists(): sc["run"] = json.loads((v / "info.json").read_text())
            except Exception as e:
                sc = {"error": f"{type(e).__name__}: {e}"}
            res.setdefault(st, {})[v.name] = sc; print(st, v.name, json.dumps(sc, default=float)[:600], flush=True)
    (ROOT / "results.json").write_text(json.dumps(res, indent=1, default=float))
    return res


def wide():
    """Both checkpoints on every video already reconstructed on this PC, scored by something every scene has:
    door heads. Real doors here are 203 cm, so (a) how far the model's own size is from that and (b) how much
    the doors in one scene disagree with each other measure the model's sense of size without any tape."""
    import shutil
    from . import auto_scale
    out_f = ROOT / "wide.json"; res = json.loads(out_f.read_text()) if out_f.exists() else {}
    sets = []
    for base in ("data/S02", "data/S02r2"):
        for fr in sorted(Path(base).glob("*_frames")):
            sc = fr.parent / fr.name[:-7]
            if (sc / "scene.npz").exists() and 20 <= len(list(fr.glob("*.jpg"))) <= 70: sets.append((f"{fr.parent.name}/{sc.name}", fr, sc))
    for extra in (Path("data/walk1"),):
        if (extra / "scene.npz").exists(): sets.append((extra.name, extra / "frames", extra))

    def brief(d):
        r = auto_scale.estimate(str(d))
        return {"scale": r.get("scale"), "doors": r.get("n_doors"), "spread_pct": round((r.get("spread") or 0) * 100, 2) if r.get("spread") is not None else None,
                "own_size_error_pct": round((r["scale"] - 1) * 100, 1) if r.get("scale") and r.get("method") == "door heads" else None, "method": r.get("method")}
    for name, fr, sc in sets:
        if name in res and "full" in res[name]: continue
        row = {}
        try: row["base"] = brief(sc)
        except Exception as e: row["base"] = {"error": str(e)}
        tmp = ROOT / "wide_tmp"
        try:
            reconstruct(str(fr), tmp, "full"); row["full"] = brief(tmp)
        except Exception as e:
            row["full"] = {"error": f"{type(e).__name__}: {e}"}
        shutil.rmtree(tmp, ignore_errors=True)
        res[name] = row; out_f.write_text(json.dumps(res, indent=1, default=float)); print(name, json.dumps(row, default=float), flush=True)
    return res


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "wide":
        wide(); sys.exit()
    if cmd == "run":
        for variant in sys.argv[2:]:
            for st, frames in SETS.items():
                out = ROOT / st / variant
                if (out / "scene.npz").exists(): print(st, variant, "already done"); continue
                try: print(st, variant, reconstruct(frames, out, variant), flush=True)
                except Exception as e:
                    import traceback; traceback.print_exc(); print(st, variant, "FAILED", e, flush=True)
        score_all()
    elif cmd == "score":
        score_all()
