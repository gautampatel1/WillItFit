"""Real-world size from things of standard size that are already in the video (doors, switch and outlet cover plates).
Tested against the depth recordings, where the true size of every frame is known. NEEDS THE GPU PC and the
`transformers` package with the OWLv2 detector (google/owlv2-base-patch16-ensemble, Apache 2.0, about 620 MB).

    python -m willitfit.recon.size_cues       -> data/eval/size_cues.json  and pictures in data/eval/cues/

For each detection the object is measured in the model's own 3D points; (standard size / measured size) is the factor
that cue says all sizes should be multiplied by. It is compared with the factor the phone's depth says is right.
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

QUERIES = ["a door", "a light switch", "an electrical outlet"]
KIND = {0: "door", 1: "plate", 2: "plate"}
STANDARD_CM = {"door": 203.0, "plate": 11.4}          # door leaf height (80 in); cover plate height (4.5 in), the same for single and double plates
MIN_SCORE = {"door": 0.25, "plate": 0.30}      # first run at 0.18 for plates gave mostly false finds (signs, lamps)
_det = None


def detect(img_rgb):
    """Boxes in the picture's own pixels: list of (kind, score, x0, y0, x1, y1)."""
    global _det
    import torch
    from transformers import Owlv2ForObjectDetection, Owlv2Processor
    if _det is None:
        name = "google/owlv2-base-patch16-ensemble"; _det = (Owlv2Processor.from_pretrained(name), Owlv2ForObjectDetection.from_pretrained(name).to("cuda").eval())
    proc, model = _det; h, w = img_rgb.shape[:2]; S = max(h, w); sq = np.full((S, S, 3), 128, np.uint8); sq[:h, :w] = img_rgb      # the detector pads to a square itself; doing it here keeps the boxes in our pixels
    inp = proc(text=[QUERIES], images=sq, return_tensors="pt").to("cuda")
    with torch.no_grad(): out = model(**inp)
    ts = torch.tensor([[S, S]], device="cuda")
    if hasattr(proc, "post_process_object_detection"): r = proc.post_process_object_detection(outputs=out, threshold=0.15, target_sizes=ts)[0]
    else:                                                   # newer versions of the package renamed it
        try: r = proc.post_process_grounded_object_detection(outputs=out, threshold=0.15, target_sizes=ts, text_labels=[QUERIES])[0]
        except TypeError: r = proc.post_process_grounded_object_detection(outputs=out, threshold=0.15, target_sizes=ts)[0]
    labs = r["labels"].tolist() if r.get("labels") is not None else [QUERIES.index(t) for t in r["text_labels"]]
    dets = []
    for s, l, b in zip(r["scores"].tolist(), labs, r["boxes"].tolist()):
        k = KIND[int(l)]
        if s >= MIN_SCORE[k] and b[2] <= w + 2 and b[3] <= h + 2: dets.append((k, float(s), *[float(v) for v in b]))
    return dets


def _patch(P, V, x, y, r):
    H, W = V.shape; x0, x1, y0, y1 = max(0, int(x - r)), min(W, int(x + r) + 1), max(0, int(y - r)), min(H, int(y + r) + 1)
    m = V[y0:y1, x0:x1]
    return np.median(P[y0:y1, x0:x1][m], axis=0) if m.sum() >= 3 else None


def measure(kind, box, P, V, img_wh, up):
    """Height of the object in the model's 3D points, cm. box is in picture pixels; P, V are the model's grid."""
    H, W = V.shape; sx, sy = W / img_wh[0], H / img_wh[1]; x0, y0, x1, y1 = box[0] * sx, box[1] * sy, box[2] * sx, box[3] * sy; bw, bh = x1 - x0, y1 - y0
    if x0 < 3 or y0 < 3 or x1 > W - 4 or y1 > H - 4: return None                      # cut off by the edge of the picture: its full height is not in view
    if kind == "door":
        if bh < 0.35 * H or bw < 0.08 * W: return None
        hs = []
        for xe in (x0 + 0.06 * bw, x1 - 0.06 * bw):                                     # the two jambs; the middle may be an open doorway
            a, b = _patch(P, V, xe, y0 + 0.03 * bh, 3), _patch(P, V, xe, y1 - 0.03 * bh, 3)
            if a is not None and b is not None: hs.append(float(abs((a - b) @ up)))      # height only: an open door leaf is nearer than its frame, and that depth must not count
        if len(hs) == 2 and abs(hs[0] - hs[1]) / max(hs) < 0.12: return float(np.mean(hs))
        return None
    if bh < 10 or bw < 5 or bh / max(bw, 1e-6) < 0.8: return None                       # too few pixels, or wider than tall (not one upright plate)
    c = _patch(P, V, (x0 + x1) / 2, (y0 + y1) / 2, max(1.5, 0.25 * min(bw, bh)))
    a, b = _patch(P, V, (x0 + x1) / 2, y0 + 0.5, 1.5), _patch(P, V, (x0 + x1) / 2, y1 - 0.5, 1.5)
    if c is None or a is None or b is None: return None
    d = float(np.linalg.norm(a - b)); flat = abs(np.linalg.norm(a - c) + np.linalg.norm(b - c) - d) / max(d, 1e-6); h = float(abs((a - b) @ up))
    return h if flat < 0.25 and h > 0.85 * d else None                                 # flat on its wall, and the wall is upright                                                  # top, middle and bottom must lie on one flat wall


def main():
    truth = json.loads(Path("data/eval/stray.json").read_text()); out = Path("data/eval/cues"); out.mkdir(parents=True, exist_ok=True); rows, shots = [], 0
    for key, t in sorted(truth.items()):
        if not key.endswith("/first") or not t.get("per_frame"): continue
        rec, part, _ = key.split("/"); pd = Path("data/stray") / rec / part; s = np.load(pd / "scene.npz", allow_pickle=True); ratio = {x["frame"]: x["size_ratio"] for x in t["per_frame"]}
        from . import scene_planner as sp
        try: up = np.asarray(sp.build_map(str(pd), scale=1.0)["basis"][2], np.float64)
        except Exception as e: print(key, "no floor found, skipped", e, flush=True); continue
        names = [str(Path(str(n)).name) for n in s["names"]]
        for v in range(0, len(names), 3):
            if names[v] not in ratio: continue
            img = cv2.cvtColor(cv2.imread(str(pd / "frames" / names[v])), cv2.COLOR_BGR2RGB); P, V = s["pts3d"][v].astype(np.float64), s["valid"][v]; shown = img.copy(); hit = False
            for kind, score, *box in detect(img):
                h = measure(kind, box, P, V, (img.shape[1], img.shape[0]), up); col = (0, 200, 0) if h else (200, 0, 0)
                cv2.rectangle(shown, (int(box[0]), int(box[1])), (int(box[2]), int(box[3])), col, 4)
                if h is None: continue
                need = 1.0 / ratio[names[v]]; said = STANDARD_CM[kind] / h; hit = True
                rows.append({"rec": rec, "part": part, "frame": names[v], "kind": kind, "score": round(score, 2), "measured_cm": round(h, 1), "cue_factor": round(said, 3), "true_factor": round(need, 3), "cue_over_true": round(said / need, 3)})
                cv2.putText(shown, f"{kind} {h:.0f}cm x{said:.2f} (true x{need:.2f})", (int(box[0]), max(40, int(box[1]) - 10)), cv2.FONT_HERSHEY_SIMPLEX, 1.3, col, 3)
            if hit and shots < 14 and v % 9 == 0: cv2.imwrite(str(out / f"{rec}_{part}_{names[v]}"), cv2.cvtColor(cv2.resize(shown, None, fx=0.4, fy=0.4), cv2.COLOR_RGB2BGR)); shots += 1
        print(key, "cues so far", len(rows), flush=True)
    res = {"detections": len(rows), "by_kind": {}, "by_part": {}, "rows": rows}
    for kind in ("door", "plate"):
        a = np.array([r["cue_over_true"] for r in rows if r["kind"] == kind])
        if len(a): res["by_kind"][kind] = {"n": int(len(a)), "median": round(float(np.median(a)), 3), "p10_p90": [round(float(x), 3) for x in np.percentile(a, [10, 90])], "typical_off_pct": round(float(np.median(np.abs(a - 1))) * 100, 1)}
    for key in sorted({(r["rec"], r["part"]) for r in rows}):
        rr = [r for r in rows if (r["rec"], r["part"]) == key]; true = float(np.median([r["true_factor"] for r in rr])); est = float(np.median([r["cue_factor"] for r in rr]))
        res["by_part"]["/".join(key)] = {"cues": len(rr), "doors": sum(r["kind"] == "door" for r in rr), "plates": sum(r["kind"] == "plate" for r in rr), "true_factor": round(true, 3), "cue_factor": round(est, 3),
                                         "off_pct_with_cues": round(abs(est / true - 1) * 100, 1), "off_pct_without": round(abs(1 / true - 1) * 100, 1)}
    b = list(res["by_part"].values())
    if b: res["summary"] = {"parts_with_a_cue": len(b), "typical_off_pct_with_cues": round(float(np.median([x["off_pct_with_cues"] for x in b])), 1), "typical_off_pct_without": round(float(np.median([x["off_pct_without"] for x in b])), 1)}
    Path("data/eval/size_cues.json").write_text(json.dumps(res, indent=1)); Path("data/eval/size_cues_done.txt").write_text("done"); print(json.dumps({k: v for k, v in res.items() if k != "rows"}, indent=1))


if __name__ == "__main__":
    main()
