"""Measured sizes of real US homes, taken from the Zillow Indoor Dataset (ZInD) annotations.

ZInD gives, for 1,575 unfurnished homes in 20 US cities, every room's outline and every door,
in units that convert to metres. This script reads those annotations (no images needed) and
writes the spread of door widths, door heights, ceiling heights and hallway widths to
benchmark/us_home_stats.json. With that file present, the app compares a reconstruction with
what real homes measure, not only with building-code limits.

    python -m willitfit.recon.zind_stats <folder with ZInD homes, or zind_response.json> [out.json]

Licence: ZInD is for academic, non-commercial use only (Zillow Data Terms of Use). The statistics
file is data derived from it, so it carries the same limit: fine for coursework and papers, not
for a product.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

PCT = (1, 5, 25, 50, 75, 95, 99)


def _short_side(vertices) -> float:
    """Width of a room outline: the short side of the tightest rectangle around it."""
    v = np.asarray(vertices, float)
    if len(v) < 3: return float("nan")
    best = np.inf
    for i in range(len(v)):
        e = v[(i + 1) % len(v)] - v[i]; n = np.linalg.norm(e)
        if n < 1e-9: continue
        t = e / n; nrm = np.array([-t[1], t[0]])
        a, b = np.ptp(v @ t), np.ptp(v @ nrm)
        if a * b < best: best, side = a * b, min(a, b)
    return float(side)


def home_sizes(d: dict) -> dict:
    """Sizes in centimetres from one home's zind_data.json."""
    out = dict(door_width=[], door_height=[], opening_width=[], ceiling=[], hallway_width=[], camera=[])
    scales = d.get("scale_meters_per_coordinate") or {}
    for floor, rooms in (d.get("merger") or {}).items():
        smpc = scales.get(floor)
        if not smpc: continue                                  # this floor could not be calibrated
        for complete in rooms.values():
            for partial in complete.values():
                for p in partial.values():
                    if not p.get("is_primary"): continue        # one outline per room, no repeats
                    T = p.get("floor_plan_transformation") or {}; L = p.get("layout_raw") or {}
                    if not T.get("scale"): continue
                    cm = float(T["scale"]) * float(smpc) * 100.0  # centimetres per local unit (camera height is 1 unit)
                    cam = float(p.get("camera_height") or 1.0) * cm
                    if not 90 <= cam <= 200: continue             # a calibration that puts the camera at an impossible height
                    out["camera"].append(cam)
                    if p.get("is_ceiling_flat") and p.get("ceiling_height"): out["ceiling"].append(float(p["ceiling_height"]) * cm)
                    for key, wname in (("doors", "door_width"), ("openings", "opening_width")):
                        w = L.get(key) or []
                        for i in range(0, len(w) - 2, 3):
                            a, b, z = np.array(w[i]), np.array(w[i + 1]), w[i + 2]
                            out[wname].append(float(np.linalg.norm(a - b)) * cm)
                            if key == "doors": out["door_height"].append(abs(float(z[1]) - float(z[0])) * cm)
                    if "hall" in str(p.get("label", "")).lower() and L.get("vertices"):
                        out["hallway_width"].append(_short_side(L["vertices"]) * cm)
    return out


def _homes(src: Path):
    """Yield each home's annotation dict from a folder of homes or from the single download file."""
    if src.is_file():
        j = json.loads(src.read_text())
        items = j.get("bundle") or j.get("value") or j
        for h in (items.values() if isinstance(items, dict) else items):
            if isinstance(h, dict) and "merger" in h: yield h
    else:
        for f in sorted(src.rglob("zind_data.json")):
            try: yield json.loads(f.read_text())
            except Exception: continue


def collect(src) -> dict:
    tot = {}; n = 0
    for h in _homes(Path(src)):
        s = home_sizes(h); n += 1
        for k, v in s.items(): tot.setdefault(k, []).extend(v)
    res = {"source": "Zillow Indoor Dataset (ZInD) annotations", "licence": "academic, non-commercial use only", "homes": n, "sizes_cm": {}}
    for k, v in tot.items():
        a = np.asarray([x for x in v if np.isfinite(x)], float)
        if k == "door_width": a = a[(a > 40) & (a < 130)]          # single hinged doors; wider ones are double or sliding doors
        if k == "door_height": a = a[(a > 150) & (a < 280)]
        if k == "ceiling": a = a[(a > 180) & (a < 500)]
        if k == "hallway_width": a = a[(a > 50) & (a < 250)]
        if len(a): res["sizes_cm"][k] = {"n": int(len(a)), **{f"p{q}": round(float(np.percentile(a, q)), 1) for q in PCT}}
    return res


API = "https://api.bridgedataoutput.com/api/v2/OData/zgindoor/Indoor/replication"     # the address the dataset's own downloader uses


def download(dest: Path) -> Path:
    """Fetch the annotation file only (no panoramas) with the user's own access token. The token is
    typed at the prompt, used for this one request and not saved anywhere."""
    import getpass
    import urllib.request
    token = getpass.getpass("Paste your ZInD server token (it will not be shown) and press Enter: ").strip()
    if not token: raise SystemExit("No token given.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(API, headers={"Authorization": f"Bearer {token}"})
    got = 0
    with urllib.request.urlopen(req, timeout=300) as r, open(dest, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk: break
            f.write(chunk); got += len(chunk); print(f"\r  downloaded {got / 1e6:.0f} MB", end="", flush=True)
    print(); return dest


if __name__ == "__main__":
    if sys.argv[1:2] == ["--download"]:
        src = download(Path("data/zind/zind_response.json")); out = Path("benchmark/us_home_stats.json")
    else:
        src = sys.argv[1]; out = Path(sys.argv[2] if len(sys.argv) > 2 else "benchmark/us_home_stats.json")
    r = collect(src); out.write_text(json.dumps(r, indent=1))
    print(f"{r['homes']} homes -> {out}")
    for k, v in r["sizes_cm"].items(): print(f"  {k:14s} n={v['n']:6d}  5%={v['p5']:6.1f}  median={v['p50']:6.1f}  95%={v['p95']:6.1f} cm")
