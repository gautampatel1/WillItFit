"""Score the video pipeline, as the app runs it, on every route that has something true to compare against.

    python -m willitfit.recon.eval_set          (on the PC; needs the scenes under data/)

Writes data/eval/latest.json and adds one line to data/eval/history.jsonl, so results before and after a
change can be laid side by side. The cases are listed in benchmark/video_truth.json.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np


def _door_case(case, items):
    from .. import app_video as av
    from . import scene_planner as sp, tour_rooms as tr
    out = {}
    for model, sid in (("main", case["scene"]), ("second", case["scene"] + "/alt")):
        try:
            sc, how = av.scale_for(sid); m = sp.build_map(str(av._dir(sid)), scale=sc)
            doors = sorted([q for q in sp.landmarks(m, m["cam"]) if q["kind"] == "doorway" and q.get("by") != "walls" and q.get("at_m") is not None], key=lambda q: q["at_m"])
            if not doors: out[model] = {"scale": round(sc, 3), "size_from": how["method"], "found": False}; continue
            q = doors[-1] if case.get("pick") == "last" else doors[0]
            from . import door_check as dc
            jw = dc.jamb_width(dc.load_points(av._dir(sid), m), m, q["x"], q["y"])
            p = tr.passage(m, q, items) or {}
            row = {"scale": round(sc, 3), "size_from": how["method"], "found": True, "width_cm": round(q["width"], 1), "width_error_cm": round(q["width"] - case["truth_width_cm"], 1), "jamb_width_cm": jw and jw["width"], "jamb_width_error_cm": jw and round(jw["width"] - case["truth_width_cm"], 1), "room_to_spare_cm": {}, "error_cm": {}}
            for k, t in case["truth_room_to_spare_cm"].items():
                v = (p.get(k) or {}).get("side")
                if v is not None: row["room_to_spare_cm"][k] = round(v, 1); row["error_cm"][k] = round(v - t, 1)
            if row["error_cm"]: row["mean_abs_error_cm"] = round(float(np.mean(np.abs(list(row["error_cm"].values())))), 1)
            out[model] = row
        except Exception as e:
            out[model] = {"error": f"{type(e).__name__}: {e}"}
    return out


def _outcome_case(case):
    from .. import app_video as av
    try:
        rid = case["route"]; d = av.DATA / rid
        c = av.check_route(rid, case["dims"], case.get("label", "Item"), True) if (d / "route.json").exists() else av.check(rid, case["dims"], case.get("label", "Item"), True)
        said = c["verdict"]; ok = (said in ("fits", "unsure")) if case["passed"] else (said in ("no", "unsure"))
        return {"app_said": said, "probability": c.get("p_fit"), "room_to_spare_cm": c.get("margin"), "really": "passed" if case["passed"] else "did not pass",
                "acceptable": bool(ok) if said != "bad_video" else None, "warnings": c.get("capture_warnings"), "doorways": c.get("doorways"),
                "sections": [{k: x.get(k) for k in ("name", "margin", "scale", "scale_from", "limited_by")} for x in (c.get("sections") or [])]}
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}


def main():
    from . import try_variants as tv
    T = json.loads(Path("benchmark/video_truth.json").read_text()); res = {"when": time.strftime("%Y-%m-%d %H:%M"), "cases": {}}
    for case in T["cases"]:
        t = time.time()
        if case["kind"] == "door": r = _door_case(case, T["items"])
        elif case["kind"] == "tapes":
            try: r = tv.score_tapes(case["scene_dir"], case["truth_file"])
            except Exception as e: r = {"error": str(e)}
        else: r = _outcome_case(case)
        r["seconds"] = round(time.time() - t); res["cases"][case["name"]] = r; print(case["name"], json.dumps(r, default=float)[:700], flush=True)
    errs = [v for c in res["cases"].values() if isinstance(c.get("main"), dict) for v in (c["main"].get("error_cm") or {}).values()]
    if errs:      # the app never claims less doubt than this
        res["rms_error_cm"] = round(float(np.sqrt(np.mean(np.square(errs)))), 1)
        Path("benchmark/video_calibration.json").write_text(json.dumps({"rms_error_cm": res["rms_error_cm"], "from": f"{len(errs)} room-to-spare readings against the depth-sensor scan", "when": res["when"]}, indent=1))
    out = Path("data/eval"); out.mkdir(parents=True, exist_ok=True)
    (out / "latest.json").write_text(json.dumps(res, indent=1, default=float))
    with open(out / "history.jsonl", "a") as f: f.write(json.dumps(res, default=float) + "\n")
    (out / "finished.txt").write_text("FINISHED")


if __name__ == "__main__":
    main()
