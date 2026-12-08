"""Find people in the frames and take their points out of the reconstruction, so a person standing in a
doorway is not read as part of the wall. NEEDS THE GPU PC (runs on the processor too, slowly).

Model: DeepLabV3 with a MobileNetV3-Large backbone from torchvision (about 44 MB, fetched once from
download.pytorch.org). Code is BSD-3-Clause; the weights' terms for commercial use are not settled.

    python -m willitfit.recon.people_mask scene SCENE_DIR      mask scene.npz and alt/scene.npz, write people.json
    python -m willitfit.recon.people_mask probe VIDEO OUT.jpg  only look: sample frames, save a picture with people tinted red
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

PERSON = 15      # class number of "person" in this model's 21 classes
_model = None


def masks(images, batch=8, min_frac=0.025):      # under 2.5% of the picture it is usually a red coat on a chair, not a person (seen on our corridor video)
    """images: (N, H, W, 3) uint8 RGB. Returns (N, H, W) bool, True on people (grown a little to cover edges)."""
    global _model
    import torch
    import torch.nn.functional as F
    from torchvision.models.segmentation import DeepLabV3_MobileNet_V3_Large_Weights as Wt, deeplabv3_mobilenet_v3_large
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    if _model is None: _model = deeplabv3_mobilenet_v3_large(weights=Wt.DEFAULT).eval().to(dev)
    mean = torch.tensor([0.485, 0.456, 0.406], device=dev).view(1, 3, 1, 1); std = torch.tensor([0.229, 0.224, 0.225], device=dev).view(1, 3, 1, 1)
    N, H, W = images.shape[:3]; k = 520.0 / min(H, W); size = (int(round(H * k)), int(round(W * k))); out = np.zeros((N, H, W), bool)
    with torch.no_grad():
        for i in range(0, N, batch):
            x = torch.from_numpy(np.ascontiguousarray(images[i:i + batch])).to(dev).permute(0, 3, 1, 2).float() / 255.0
            x = F.interpolate((x - mean) / std, size=size, mode="bilinear", align_corners=False)
            lab = _model(x)["out"].argmax(1, keepdim=True).float()
            m = F.interpolate((lab == PERSON).float(), size=(H, W), mode="nearest")[:, 0].cpu().numpy() > 0.5
            for j in range(len(m)):
                if m[j].mean() >= min_frac: out[i + j] = cv2.dilate(m[j].astype(np.uint8), np.ones((9, 9), np.uint8)) > 0      # specks are ignored
    return out


def scene(sd):
    sd = Path(sd); info = {}
    for name, p in (("main", sd / "scene.npz"), ("second", sd / "alt" / "scene.npz")):
        if not p.exists(): continue
        z = np.load(p, allow_pickle=True); d = {k: z[k] for k in z.files}
        base = d["valid_before_people"] if "valid_before_people" in d else d["valid"]
        pm = masks(d["images"]); frames = pm.reshape(len(pm), -1).any(1)
        info[name] = {"frames_with_people": int(frames.sum()), "frames": int(len(pm)), "share_of_points_removed_pct": round(float((base & pm).sum()) / max(1, int(base.sum())) * 100, 2)}
        if frames.any() or "valid_before_people" in d:
            d["valid_before_people"] = base; d["valid"] = base & ~pm; np.savez_compressed(p, **d)
    (sd / "people.json").write_text(json.dumps(info, indent=1)); return info


def probe(video, out_jpg, n=40):
    cap = cv2.VideoCapture(str(video)); total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)); ims = []
    for i in np.linspace(0, max(0, total - 1), n).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i)); ok, f = cap.read()
        if ok:
            h, w = f.shape[:2]; k = 518.0 / max(h, w); ims.append(cv2.cvtColor(cv2.resize(f, (int(w * k), int(h * k))), cv2.COLOR_BGR2RGB))
    ims = np.stack(ims); pm = masks(ims); tiles = []
    for im, m in list(zip(ims, pm))[::max(1, len(ims) // 10)][:10]:
        t = im.copy(); t[m] = (0.45 * t[m] + 0.55 * np.array([255, 0, 0])).astype(np.uint8); tiles.append(cv2.resize(t, (t.shape[1] // 2, t.shape[0] // 2)))
    cv2.imwrite(str(out_jpg), cv2.cvtColor(cv2.hconcat(tiles), cv2.COLOR_RGB2BGR))
    res = {"video": str(video), "frames_looked_at": len(ims), "frames_with_people": int(pm.reshape(len(pm), -1).any(1).sum()), "mean_share_of_picture_pct": round(float(pm.mean()) * 100, 2)}
    Path(str(out_jpg) + ".json").write_text(json.dumps(res)); return res


if __name__ == "__main__":
    print(json.dumps(scene(sys.argv[2]) if sys.argv[1] == "scene" else probe(sys.argv[2], sys.argv[3])), flush=True)
