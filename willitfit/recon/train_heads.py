"""Fine-tune the output heads of the commercial-safe model against the phone's own depth (Stray Scanner recordings).
The image encoder and the shared transformer stay frozen; only the depth/ray head, pose head and size head learn.
NEEDS THE GPU PC.

    python -m willitfit.recon.train_heads --train Livingroom Parking Stairs --test Room Bedroom --steps 600

Writes data/models/heads_ft.pt (only the trained parts) and data/eval/train_log.json. The honest test is the
"whole part" check at the end: each held-out part is rebuilt 60 frames at a time, as the app does, before and after.
"""
from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

import cv2
import numpy as np
import torch

TRAIN_PARTS = ("dpt_feature_head", "dpt_regressor_head", "pose_head", "scale_head", "scale_token")
MAX_M, VIEWS = 4.5, 4


def parts_of(recs, root=Path("data/stray")):
    out = []
    for r in recs:
        for pd in sorted((root / r).glob("part*")):
            if (pd / "phone_depth.npz").exists():
                L = np.load(pd / "phone_depth.npz", allow_pickle=True); out.append({"dir": pd, "names": [str(n) for n in L["names"]], "depth": L["depth_cm"], "conf": L["confidence"]})
    return out


def to_cuda(views):
    for v in views:
        for k, x in list(v.items()):
            if torch.is_tensor(x): v[k] = x.to("cuda")
    return views


def labels(part, idx, hw):
    d = np.stack([cv2.resize(part["depth"][i], (hw[1], hw[0]), interpolation=cv2.INTER_NEAREST) for i in idx]) / 100.0
    c = np.stack([cv2.resize(part["conf"][i], (hw[1], hw[0]), interpolation=cv2.INTER_NEAREST) for i in idx])
    return torch.from_numpy(d).cuda(), torch.from_numpy((c >= 2) & (d > 0.2) & (d < MAX_M)).cuda()


def window(part, rng):
    n = len(part["names"]); stride = rng.choice((1, 1, 2, 3)); a = rng.randrange(0, max(1, n - stride * (VIEWS - 1)))
    return [min(n - 1, a + stride * k) for k in range(VIEWS)]


def step_loss(model, part, idx):
    from mapanything.utils.image import load_images
    views = to_cuda(load_images([str(part["dir"] / "frames" / part["names"][i]) for i in idx]))
    with torch.autocast("cuda", dtype=torch.bfloat16):
        preds = model(views)
    z = torch.stack([p["pts3d_cam"][0, ..., 2].float() for p in preds]); gt, ok = labels(part, idx, z.shape[1:]); ok = ok & (z > 0.05)
    if ok.sum() < 1000: return None, None
    lg = torch.log(z[ok]) - torch.log(gt[ok]); return lg.abs().mean(), float(torch.exp(lg.median()))


@torch.no_grad()
def whole_parts(model, parts):
    """The app's way: 60 frames at once. Per frame: size ratio (model/phone) and shape error after fixing the size."""
    from mapanything.utils.image import load_images
    rows = []
    for part in parts:
        views = load_images([str(part["dir"] / "frames" / n) for n in part["names"]])
        preds = model.infer(views, memory_efficient_inference=True, use_amp=True, amp_dtype="bf16", apply_mask=False, mask_edges=False, apply_confidence_mask=False)
        for i, p in enumerate(preds):
            z = p["depth_z"][0, ..., 0].float(); gt, ok = labels(part, [i], z.shape); gt, ok = gt[0], ok[0] & (z > 0.05)
            if ok.sum() < 2000: continue
            r = float((z[ok] / gt[ok]).median()); rows.append((r, float((z[ok] / r - gt[ok]).abs().median()) * 100, float((z[ok] - gt[ok]).abs().median()) * 100))
        del preds; torch.cuda.empty_cache()
    a = np.array(rows)
    return {"frames": len(a), "size_ratio_median": round(float(np.median(a[:, 0])), 3), "size_ratio_5_95": [round(float(x), 3) for x in np.percentile(a[:, 0], [5, 95])],
            "size_off_pct_typical": round(float(np.median(np.abs(a[:, 0] - 1))) * 100, 1), "shape_cm": round(float(np.median(a[:, 1])), 1), "asis_cm": round(float(np.median(a[:, 2])), 1)}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--train", nargs="+", required=True); ap.add_argument("--test", nargs="+", required=True)
    ap.add_argument("--steps", type=int, default=600); ap.add_argument("--lr", type=float, default=1e-5)
    ap.add_argument("--parts", nargs="+", default=list(TRAIN_PARTS), help="which parts of the model learn"); ap.add_argument("--tag", default="heads_ft"); a = ap.parse_args()
    from mapanything.models import MapAnything
    rng = random.Random(0); torch.manual_seed(0); tr, te = parts_of(a.train), parts_of(a.test)
    model = MapAnything.from_pretrained("facebook/map-anything-apache").to("cuda").eval()
    for n, p in model.named_parameters(): p.requires_grad_(n.split(".")[0] in a.parts)
    params = [p for p in model.parameters() if p.requires_grad]; opt = torch.optim.AdamW(params, lr=a.lr, weight_decay=0.0)
    log = {"parts": a.parts, "train": a.train, "test": a.test, "train_parts": len(tr), "test_parts": len(te), "trainable_million": round(sum(p.numel() for p in params) / 1e6, 1), "lr": a.lr, "curve": []}
    out = Path(f"data/eval/train_log_{a.tag}.json"); out.parent.mkdir(parents=True, exist_ok=True); Path("data/models").mkdir(parents=True, exist_ok=True)
    fixed = [(p, window(p, random.Random(i))) for i, p in enumerate(te * 6)][:30]                 # the same held-out windows every time

    def held_out():
        with torch.no_grad():
            r = [step_loss(model, p, idx) for p, idx in fixed]
        r = [(float(l), s) for l, s in r if l is not None]; return round(float(np.mean([x[0] for x in r])), 4), round(float(np.median([x[1] for x in r])), 3)
    log["before_whole_parts"] = whole_parts(model, te); print("before", log["before_whole_parts"], flush=True)
    l0, s0 = held_out(); log["curve"].append({"step": 0, "held_out_loss": l0, "held_out_size_ratio": s0}); print(log["curve"][-1], flush=True); best = l0; t0 = time.time(); run = []
    for step in range(1, a.steps + 1):
        part = rng.choice(tr); loss, _ = step_loss(model, part, window(part, rng))
        if loss is None: continue
        opt.zero_grad(set_to_none=True); loss.backward(); torch.nn.utils.clip_grad_norm_(params, 1.0); opt.step(); run.append(float(loss))
        if step % 100 == 0 or step == a.steps:
            l, s = held_out(); log["curve"].append({"step": step, "train_loss": round(float(np.mean(run[-100:])), 4), "held_out_loss": l, "held_out_size_ratio": s, "minutes": round((time.time() - t0) / 60, 1)}); print(log["curve"][-1], flush=True)
            if l < best:
                best = l; torch.save({n: p.detach().cpu() for n, p in model.named_parameters() if p.requires_grad}, f"data/models/{a.tag}.pt"); log["best_step"] = step
            out.write_text(json.dumps(log, indent=1))
    if "best_step" in log:
        sd = torch.load(f"data/models/{a.tag}.pt"); model.load_state_dict(sd, strict=False)
    log["after_whole_parts"] = whole_parts(model, te); print("after", log["after_whole_parts"], flush=True)
    log["after_whole_parts_on_training_places"] = whole_parts(model, tr[:4])
    out.write_text(json.dumps(log, indent=1)); Path(f"data/eval/train_done_{a.tag}.txt").write_text("done")


if __name__ == "__main__":
    main()
