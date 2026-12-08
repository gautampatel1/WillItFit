"""Room-by-room results from an apartment tour.

A tour wanders, looks around and doubles back, so "from the start to the end" means nothing. What a tour
does contain is every doorway the camera walked through. For each one this measures, from the 3D
reconstruction around it only (2.5 m either side, so drift elsewhere in the video does not matter):
the clear width, and the room to spare for a few items carried through it, with both reconstruction models.

NEEDS THE GPU PC.    python -m willitfit.recon.tour_rooms NAME VIDEO
Writes data/uploads/NAME/rooms/doors.json and one picture per doorway.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ITEMS = json.loads(__import__("os").environ["WIF_ITEMS"]) if __import__("os").environ.get("WIF_ITEMS") else {"dresser 160x50x96": [160, 50, 96], "3-seat sofa 227x95x83": [227, 95, 83], "fridge 70x70x180": [70, 70, 180]}


def crop(m, c, half_cm=260.0):
    """The part of the map within half_cm of map cell c, as a map of its own (much faster to plan in)."""
    r = int(half_cm / m["res"]); ny, nx = m["shape"]
    x0, x1 = max(0, int(c[0]) - r), min(nx, int(c[0]) + r); y0, y1 = max(0, int(c[1]) - r), min(ny, int(c[1]) + r)
    k = (m["ix"] >= x0) & (m["ix"] < x1) & (m["iy"] >= y0) & (m["iy"] < y1)
    mm = dict(m); mm["ix"], mm["iy"], mm["hh"] = m["ix"][k] - x0, m["iy"][k] - y0, m["hh"][k]; mm["shape"] = (y1 - y0, x1 - x0)
    cam = np.asarray(m["cam"], float); inside = (cam[:, 0] >= x0 + 2) & (cam[:, 0] < x1 - 2) & (cam[:, 1] >= y0 + 2) & (cam[:, 1] < y1 - 2)
    return mm, np.array([x0, y0], float), inside


def passage(m, door, items=ITEMS, reach=140.0):
    """Room to spare for each item through one doorway, planned on the local map only."""
    from . import scene_planner as sp
    c = np.asarray(m["cam"], float); s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))] * m["res"]; at = door["at_m"] * 100.0
    P = lambda d: np.array([np.interp(np.clip(d, 0, s[-1]), s, c[:, 0]), np.interp(np.clip(d, 0, s[-1]), s, c[:, 1])])  # noqa: E731
    mm, off, inside = crop(m, (door["x"], door["y"]))
    # the stretch of the walk that runs through this doorway, and nothing from other passes through the same place
    i = int(np.argmin(np.abs(s - at))); a = b = i
    while a > 0 and inside[a - 1] and s[i] - s[a - 1] < 300: a -= 1
    while b < len(c) - 1 and inside[b + 1] and s[b + 1] - s[i] < 300: b += 1
    if b - a < 3: return None
    mm["cam"] = c[a:b + 1] - off; mm["endpoints"] = (P(max(at - reach, s[a])) - off, P(min(at + reach, s[b])) - off); mm["carriers"] = True
    out = {}
    for name, dims in items.items():
        try:
            side, (foot, up) = sp.room_to_spare(mm, dims); head = sp.head_margin(mm, foot, up) if side > 0 else None
            out[name] = {"side": round(float(side), 1), "head": None if head is None else round(float(head), 1), "carried": f"{foot[0]:.0f}x{foot[1]:.0f} on the floor, {up:.0f} tall"}
        except Exception as e:
            out[name] = {"error": f"{type(e).__name__}: {e}"}
    return out


def run(name):
    import cv2
    from . import scene_planner as sp, auto_scale, frame_views as fv
    d = Path("data/uploads") / name; out = d / "rooms"; out.mkdir(parents=True, exist_ok=True)
    rj = d / "route.json" if (d / "route.json").exists() else d / "route_single.json"
    R = json.loads(rj.read_text()); rate = R.get("rate", 2.0); rows = []
    for x in R["sections"]:
        for model, sub in (("first", ""), ("second", "alt")):
            sd = d / x["name"] / sub if sub else d / x["name"]
            if not (sd / "scene.npz").exists(): continue
            try:
                r = auto_scale.estimate(str(sd))
                raw = np.load(sd / "scene.npz", allow_pickle=True); own = float(np.median(raw["metric_scaling_factor"])) if "metric_scaling_factor" in raw.files else None
                info = {"section": x["name"], "model": model, "door_scale": r.get("scale") if r.get("method") == "door heads" else None, "doors_overhead": r.get("n_doors"),
                        "door_head_own_units_cm": r.get("door_head_raw"), "ceiling_own_units_cm": r.get("ceiling_raw"), "camera_h_own_units_cm": r.get("camera_height_raw")}
                for label, sc in (("standard203", info["door_scale"]), ("own", 1.0)):
                    if not sc: continue
                    m = sp.build_map(str(sd), scale=sc); marks = sp.landmarks(m, m["cam"])
                    doors = [q for q in marks if q["kind"] == "doorway" and q.get("at_m") is not None]
                    L = float(np.linalg.norm(np.diff(m["cam"], axis=0), axis=1).sum() * m["res"]) / 100
                    rows.append(dict(info, scale_used=label, scale=sc, summary=True, route_m=round(L, 1), phone_cm=round((r.get("camera_height_raw") or 0) * sc), ceiling_cm=round((r.get("ceiling_raw") or 0) * sc),
                                     corridors=[(round(q["at_m"], 1), round(q["width"])) for q in marks if q["kind"] == "corridor" and q.get("at_m") is not None],
                                     doorways=[(round(q["at_m"], 1), round(q["width"])) for q in doors], warnings=sp.capture_warnings(m)))
                    S = fv.Scene(str(sd), m) if label == "own" else None
                    for k, dr in enumerate(doors):
                        view = int(np.argmin(np.linalg.norm(m["cam"] - np.array([dr["x"], dr["y"]]), axis=1)))
                        slot = x["slots"][min(view, len(x["slots"]) - 1)]
                        row = dict(info, scale_used=label, scale=sc, at_m=round(dr["at_m"], 1), width_cm=round(dr["width"], 1), view=view, time_s=round(slot / rate, 1), passage=passage(m, dr) if label == "own" else None)
                        if S is not None:        # a picture of the doorway, to tell which room it is
                            try:
                                dd = np.array(dr["dir"]); face = np.array([-dd[1], dd[0]])
                                v = S.best_view(dr["x"], dr["y"], at_cm=dr["at_m"] * 100.0, face=face, want=(110.0, 420.0))
                                if v is None: v = view
                                img, f = S.canvas(v, out_h=480); fv.draw_opening(S, img, f, v, dr, [])
                                tslot = x["slots"][min(v, len(x["slots"]) - 1)] / rate
                                cv2.putText(img, f"{x['name']} {model} t={tslot:.0f}s w={dr['width']:.0f}", (8, 24), 0, 0.6, (0, 255, 255), 2)
                                fn = f"{x['name']}_{model}_{k}_t{int(tslot):03d}.jpg"; cv2.imwrite(str(out / fn), img); row["picture"] = fn; row["picture_time_s"] = round(tslot, 1)
                            except Exception as e:
                                row["picture_error"] = str(e)
                        rows.append(row); print(json.dumps({q: row[q] for q in ("section", "model", "scale_used", "time_s", "width_cm")}), flush=True)
                if not rows or rows[-1].get("section") != x["name"]: rows.append(dict(info, note="no doorway found on the walk"))
            except Exception as e:
                rows.append({"section": x["name"], "model": model, "error": f"{type(e).__name__}: {e}"}); print("ERROR", x["name"], model, e, flush=True)
            (out / "doors.json").write_text(json.dumps(rows, indent=1, default=float))
    (out / "finished.txt").write_text("FINISHED")


if __name__ == "__main__":
    if len(sys.argv) == 2: run(sys.argv[1]); sys.exit()
    name, video = sys.argv[1], sys.argv[2]
    from .try_videos import prepare
    prepare(name, video)
    run(name)
