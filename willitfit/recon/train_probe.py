"""Does training MapAnything fit on this graphics card? Runs one training-style step (forward WITH gradients, backward)
at several numbers of views and with different parts of the model left trainable, and records the peak memory.
It changes nothing: no weights are saved.      python -m willitfit.recon.train_probe      -> data/eval/train_probe.json
"""
import glob
import json
import time
from pathlib import Path

import torch


def main():
    from mapanything.models import MapAnything
    from mapanything.utils.image import load_images
    out = {"gpu": torch.cuda.get_device_name(0), "gpu_total_gb": round(torch.cuda.get_device_properties(0).total_memory / 2**30, 1), "runs": []}
    files = sorted(glob.glob("data/walk1/key/*.jpg"))[::8]
    model = MapAnything.from_pretrained("facebook/map-anything-apache").to("cuda").train()
    names = [n for n, _ in model.named_parameters()]; tops = sorted({n.split(".")[0] for n in names}); out["parts"] = {t: round(sum(p.numel() for n, p in model.named_parameters() if n.split(".")[0] == t) / 1e6, 1) for t in tops}
    plans = {"heads only": lambda n: not n.startswith(("encoder", "info_sharing")), "heads + shared transformer": lambda n: not n.startswith("encoder"), "everything": lambda n: True}
    for plan, pick in plans.items():
        for n, p in model.named_parameters(): p.requires_grad_(bool(pick(n)))
        train_m = round(sum(p.numel() for p in model.parameters() if p.requires_grad) / 1e6, 1)
        for nv in (2, 4, 8):
            row = {"trainable": plan, "trainable_million": train_m, "views": nv}
            try:
                torch.cuda.empty_cache(); torch.cuda.reset_peak_memory_stats(); t = time.time()
                views = load_images(files[:nv])
                for v in views:
                    for k, x in list(v.items()):
                        if torch.is_tensor(x): v[k] = x.to("cuda")
                with torch.autocast("cuda", dtype=torch.bfloat16):
                    preds = model(views)
                    loss = sum(x.float().abs().mean() for p in preds for x in p.values() if torch.is_tensor(x) and x.requires_grad)
                loss.backward(); model.zero_grad(set_to_none=True)
                row.update(ok=True, peak_gb=round(torch.cuda.max_memory_allocated() / 2**30, 1), seconds=round(time.time() - t, 1))
            except Exception as e:
                row.update(ok=False, error=f"{type(e).__name__}: {str(e)[:160]}", peak_gb=round(torch.cuda.max_memory_allocated() / 2**30, 1))
                model.zero_grad(set_to_none=True)
            out["runs"].append(row); print(row, flush=True)
            Path("data/eval").mkdir(parents=True, exist_ok=True); Path("data/eval/train_probe.json").write_text(json.dumps(out, indent=1))
            if not row["ok"]: break
    Path("data/eval/train_probe_done.txt").write_text("done")


if __name__ == "__main__":
    main()
