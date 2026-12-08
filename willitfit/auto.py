"""Video in, verdict out: reconstruction -> automatic choke points and turns -> fit engine.

    python -m willitfit.auto <scene_dir> --item 160 50 96      (your own size, cm)
    python -m willitfit.auto <scene_dir> --product PR03        (an item from benchmark/products.csv)
    options: --scale 1.0   true size / size read in the scene, from one known reference
             --sd 4.0      uncertainty put on every video width, cm

Each choke point becomes a straight gap; each change of direction of the walked route
becomes a right-angle turn between the widths before and after it.
"""
from __future__ import annotations
import argparse
from .geometry import Box, Doorway, HallwayTurn, Measurement, Path
from .recon.clearance_profile import load, profile, choke_points, turns
from .uncertainty import probability_of_fit, clearance_margin

SURE = 0.90


def path_from_scene(scene_dir, scale=1.0, sd=4.0, default_height=203.0):
    pts, cams, up, names = load(scene_dir)
    prof = profile(pts, cams, up)
    ch, tn = choke_points(prof), turns(prof)
    ok_h = lambda h: h == h and h is not None and h > 150  # noqa: E731
    items = []
    for c in ch:
        h = c["height"] if ok_h(c["height"]) else default_height / scale
        items.append((c["s"], "gap", c, h))
    for t in tn:
        h = t["height"] if ok_h(t["height"]) else default_height / scale
        # a choke point just after the turn is the opening being turned into
        after = [c["width"] for c in ch if 0 <= c["s"] - t["s"] <= 150]
        if after: t = dict(t, arm_out=min(after + [t["arm_out"]]))
        items.append((t["s"], "turn", t, h))
    segs = []
    for k, (s, kind, d, h) in enumerate(sorted(items, key=lambda x: x[0])):
        where = f"{s * scale / 100:.1f} m"
        if kind == "gap":
            segs.append(Doorway(Measurement(d["width"] * scale, sd, f"g{k}.width"),
                                Measurement(h * scale, 2 * sd, f"g{k}.height"), name=f"gap at {where}"))
        else:
            segs.append(HallwayTurn(Measurement(d["arm_in"] * scale, sd, f"t{k}.arm_in"),
                                    Measurement(d["arm_out"] * scale, sd, f"t{k}.arm_out"),
                                    Measurement(h * scale, 2 * sd, f"t{k}.height"),
                                    name=f"turn of {d['angle']:.0f} deg at {where}"))
    return Path(segs)


def check(scene_dir, obj, scale=1.0, sd=4.0, n=6000):
    path = path_from_scene(scene_dir, scale, sd)
    if not path.segments:
        return None
    pr = probability_of_fit(path, obj, n=n); p = float(pr["P(fit)"])
    rows = []
    for seg in path.segments:
        ms = seg.measurements()
        size = f"{ms[0].mean:.0f} cm" if isinstance(seg, Doorway) else f"{ms[0].mean:.0f} -> {ms[1].mean:.0f} cm"
        rows.append((seg.name, size, float(pr.get(f"P({seg.name})", 1.0)), float(clearance_margin(Path([seg]), obj))))
    verdict = "fits" if p >= SURE else "will not fit" if p <= 1 - SURE else "too close to call"
    return dict(verdict=verdict, p_fit=p, rows=rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene_dir")
    ap.add_argument("--item", nargs=3, type=float, metavar=("L", "D", "H"))
    ap.add_argument("--product")
    ap.add_argument("--scale", type=float, default=1.0); ap.add_argument("--sd", type=float, default=4.0)
    a = ap.parse_args()
    if a.product:
        from .runner import load_products
        obj, label = next((o, r["product_name"]) for r, o, _ in load_products() if r["product_id"] == a.product)
    else:
        L, D, H = a.item; label = f"{L:.0f} x {D:.0f} x {H:.0f} cm"
        obj = Box(Measurement(L, 0.5, "item.length"), Measurement(D, 0.5, "item.depth"), Measurement(H, 0.5, "item.height"), name="item")
    r = check(a.scene_dir, obj, a.scale, a.sd)
    if r is None:
        print("No choke points found in this video."); return
    print(f"{label} -> {r['verdict'].upper()}  (confidence it fits: {r['p_fit']:.0%})")
    for name, size, p, m in r["rows"]:
        print(f"   {name}: {size}, chance of passing {p:.0%}, room to spare {m:+.1f} cm")


if __name__ == "__main__":
    main()
