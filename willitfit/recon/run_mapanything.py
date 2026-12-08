"""Run MapAnything on a folder of keyframes and save a scene file. NEEDS THE GPU PC.

Output `scene.npz` (all lengths in centimetres):
    pts3d   (V, H, W, 3) float32  world-frame points per pixel
    valid   (V, H, W)    bool     model mask and confidence above the 10th percentile
    conf    (V, H, W)    float16  per-pixel confidence
    images  (V, H, W, 3) uint8    the exact images the points belong to (use these for
                                  clicking and marker detection, so pixels line up)
    intrinsics (V,3,3), poses (V,4,4) cam-to-world (OpenCV axes), names (V,)
Also writes `scene_preview.ply`, a subsampled coloured point cloud for MeshLab or
CloudCompare.

Usage (from the repository root, in the `mapanything` conda environment):
    python -m willitfit.recon.run_mapanything FRAMES_DIR OUT_DIR
"""

from __future__ import annotations

import argparse
import os
import time
from pathlib import Path

import numpy as np

os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")

M_TO_CM = 100.0


def _np(x):
    return x.detach().float().cpu().numpy() if hasattr(x, "detach") else np.asarray(x)


def lens_views(files, fx_fraction):
    """Views with the camera lens stated, prepared the way the model's own documentation says:
    the original picture plus its lens matrix, passed through preprocess_inputs (which resizes both together)."""
    import torch
    from PIL import Image
    from mapanything.utils.image import preprocess_inputs
    views = []
    for f in files:
        im = Image.open(f).convert("RGB"); w, h = im.size; fpx = float(fx_fraction) * min(w, h)
        views.append({"img": im, "intrinsics": torch.tensor([[fpx, 0, w / 2], [0, fpx, h / 2], [0, 0, 1]], dtype=torch.float32)})
    return preprocess_inputs(views)


def run(frames_dir: str, out_dir: str, model_id: str = "facebook/map-anything-apache",
        minibatch_size=None, fx_fraction=None, head_weights=None):
    import torch
    from mapanything.models import MapAnything
    from mapanything.utils.image import load_images

    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cpu":
        print("WARNING: CUDA not available; this will be very slow.")
    else:
        print(f"GPU: {torch.cuda.get_device_name(0)}")

    files = sorted(str(p) for p in Path(frames_dir).glob("*.jpg"))
    if not files:
        raise FileNotFoundError(f"No .jpg frames in {frames_dir}")
    print(f"{len(files)} frames; loading model {model_id} ...")
    model = MapAnything.from_pretrained(model_id).to(device)
    if head_weights:      # output heads fine-tuned on our own depth recordings (train_heads.py)
        missing, unexpected = model.load_state_dict(torch.load(head_weights, map_location=device), strict=False)
        print(f"Fine-tuned heads loaded from {head_weights} ({len(unexpected)} unexpected names)")
    views = load_images(files)
    if fx_fraction:      # the lens is known from the video file: tell the model instead of letting it guess
        views = lens_views(files, fx_fraction); print(f"Lens given from the video file: focal length {fx_fraction:.3f} x short side")

    t0 = time.time()
    preds = model.infer(views, memory_efficient_inference=True, minibatch_size=minibatch_size,
                        use_amp=True, amp_dtype="bf16", apply_mask=True, mask_edges=True,
                        apply_confidence_mask=False, confidence_percentile=10)
    print(f"Inference took {time.time() - t0:.1f} s")
    if device == "cuda":
        print(f"Peak GPU memory: {torch.cuda.max_memory_allocated() / 2**30:.1f} GB")

    pts, conf, mask, imgs, K, poses, scales = [], [], [], [], [], [], []
    for p in preds:
        pts.append(_np(p["pts3d"])[0] * M_TO_CM)
        conf.append(_np(p["conf"])[0])
        mask.append(_np(p["mask"])[0][..., 0] > 0.5)
        img = _np(p["img_no_norm"])[0]
        imgs.append(np.clip(img * 255 if img.max() <= 1.0 else img, 0, 255).astype(np.uint8))
        K.append(_np(p["intrinsics"])[0])
        pose = _np(p["camera_poses"])[0].copy()
        pose[:3, 3] *= M_TO_CM
        poses.append(pose)
        scales.append(float(_np(p["metric_scaling_factor"]).ravel()[0]))

    pts, conf, mask = np.stack(pts).astype(np.float32), np.stack(conf), np.stack(mask)
    thr = np.percentile(conf[mask], 10) if mask.any() else -np.inf
    valid = mask & (conf >= thr) & np.all(np.isfinite(pts), axis=-1)

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out / "scene.npz", pts3d=pts, valid=valid, conf=conf.astype(np.float16),
                        images=np.stack(imgs), intrinsics=np.stack(K), poses=np.stack(poses),
                        names=np.array([Path(f).name for f in files]),
                        metric_scaling_factor=np.array(scales), model_id=model_id)
    write_ply(out / "scene_preview.ply", pts[valid], np.stack(imgs)[valid])
    print(f"Saved {out / 'scene.npz'} and scene_preview.ply ({valid.sum():,} valid points)")


def write_ply(path, xyz, rgb, max_points=400_000, seed=0):
    rng = np.random.default_rng(seed)
    if len(xyz) > max_points:
        idx = rng.choice(len(xyz), max_points, replace=False)
        xyz, rgb = xyz[idx], rgb[idx]
    with open(path, "wb") as f:
        f.write((f"ply\nformat binary_little_endian 1.0\nelement vertex {len(xyz)}\n"
                 "property float x\nproperty float y\nproperty float z\n"
                 "property uchar red\nproperty uchar green\nproperty uchar blue\nend_header\n").encode())
        rec = np.empty(len(xyz), dtype=[("x", "<f4"), ("y", "<f4"), ("z", "<f4"),
                                         ("r", "u1"), ("g", "u1"), ("b", "u1")])
        rec["x"], rec["y"], rec["z"] = xyz[:, 0], xyz[:, 1], xyz[:, 2]
        rec["r"], rec["g"], rec["b"] = rgb[:, 0], rgb[:, 1], rgb[:, 2]
        f.write(rec.tobytes())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("frames_dir")
    ap.add_argument("out_dir")
    ap.add_argument("--model", default="facebook/map-anything-apache",
                    help="facebook/map-anything-apache (Apache 2.0) or facebook/map-anything")
    ap.add_argument("--head-weights", default=None, help="fine-tuned output heads to load on top of the model")
    ap.add_argument("--fx-fraction", type=float, default=None, help="lens known from the video file: focal length / short side of the frame")
    ap.add_argument("--minibatch-size", type=int, default=None,
                    help="set to 1 if you run out of GPU memory")
    a = ap.parse_args()
    run(a.frames_dir, a.out_dir, a.model, a.minibatch_size, a.fx_fraction, a.head_weights)


if __name__ == "__main__":
    main()
