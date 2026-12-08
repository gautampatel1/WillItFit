"""Cut sheet for an L-profile (sofa) cardboard proxy, drawn to scale with a cut list.

The proxy is the calibrated side profile extruded along the sofa's length: two identical
side panels plus six strips that close the shape. Building it exactly to these numbers
matters: the trial tests the model, so the proxy must BE the model.

Usage:  python -m benchmark.proxy_sheet PR03      -> benchmark/proxies/PR03_proxy.pdf/.png
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from willitfit.runner import load_products  # noqa: E402

OUT = Path(__file__).with_name("proxies")


def sheet(pid: str):
    prods = {r["product_id"]: (r, o) for r, o, _ in load_products()}
    r, p = prods[pid]
    if not hasattr(p, "vertices"):
        raise SystemExit(f"{pid} is a box product; cut a plain box from products.csv")
    xs, ys = p.vertices({})
    V = np.c_[xs[0], ys[0]]
    L = float(p.length.mean)
    names = ["bottom", "rear face", "top of back", "sloped back front", "seat / arm top", "front face"]
    edges = [(V[i], V[(i + 1) % 6]) for i in range(6)]
    strips = [(n, float(np.linalg.norm(b - a))) for n, (a, b) in zip(names, edges)]
    area = 2 * 0.5 * abs(np.dot(V[:, 0], np.roll(V[:, 1], 1)) - np.dot(V[:, 1], np.roll(V[:, 0], 1))) \
        + sum(w * L for _, w in strips)

    fig = plt.figure(figsize=(8.5, 11), dpi=150)
    ax = fig.add_axes([0.1, 0.42, 0.8, 0.5])
    ax.fill(V[:, 0], V[:, 1], color="#e9d8b4", ec="#5a4630", lw=2)
    for i, (n, w) in enumerate(strips):
        a, b = edges[i]
        mid = (a + b) / 2
        nrm = np.array([b[1] - a[1], a[0] - b[0]])
        nrm = nrm / np.linalg.norm(nrm)
        ax.annotate(f"{w:.1f}", mid + 7 * nrm, ha="center", va="center", fontsize=10, color="#b0302a")
    offsets = [(4, -12), (4, -12), (6, -14), (-62, 6), (6, -12), (4, 6)]  # per vertex, no overlaps
    for (x, y), off in zip(V, offsets):
        ax.plot(x, y, "o", color="#5a4630", ms=4)
        ax.annotate(f"({x:.1f}, {y:.1f})", (x, y), xytext=off,
                    textcoords="offset points", fontsize=7, color="#555")
    ax.set_aspect("equal")
    ax.set_xlim(-15, V[:, 0].max() + 25)
    ax.set_ylim(-20, V[:, 1].max() + 20)
    ax.set_xlabel("depth from front (cm)")
    ax.set_ylabel("height (cm)")
    ax.grid(alpha=0.3)
    ax.set_title(f"{pid} {r['product_name']}: side panel (cut 2), to scale, cm\n"
                 f"diagonal depth {p.min_width():.1f} cm (listing {float(r['diagonal_depth_cm']):.1f}); "
                 f"legs removed", fontsize=10)

    tx = fig.add_axes([0.08, 0.04, 0.84, 0.33])
    tx.axis("off")
    lines = [f"CUT LIST  (length of every strip = sofa length {L:.1f} cm)", ""]
    lines += [f"  2 x side panel  (shape above; vertices in cm from the front-bottom corner)"]
    lines += [f"  1 x {n:<18} {w:6.1f} cm x {L:.1f} cm" for n, w in strips]
    lines += ["", f"  Cardboard needed: about {area / 1e4:.1f} m^2 (double-wall appliance boxes)",
              "",
              "BUILD", "  * Glue/tape strips to the side-panel edges in the order listed; keep all faces flat.",
              "  * Add 2-3 internal cross braces between the side panels so it cannot flex or squash.",
              "  * After building, measure depth, height and the diagonal depth with a straight edge",
              "    and write them in products.csv (notes column). The trial is only valid if they",
              "    match this sheet within 1 cm.",
              "", "HOOK TRIAL (see CAPTURE_PROTOCOL.md, section 5)",
              f"  * Prediction: stood on end, it passes a door with clear width >= {p.hook_min_width:.1f} cm",
              f"    (planner), although its diagonal depth is {p.min_width():.1f} cm."]
    tx.text(0, 1, "\n".join(lines), va="top", family="monospace", fontsize=8.6)
    OUT.mkdir(exist_ok=True)
    for ext in ("pdf", "png"):
        fig.savefig(OUT / f"{pid}_proxy.{ext}")
    plt.close(fig)
    print(f"-> {OUT / (pid + '_proxy.pdf')}  ({area / 1e4:.1f} m^2 cardboard)")


if __name__ == "__main__":
    sheet(sys.argv[1] if len(sys.argv) > 1 else "PR03")
