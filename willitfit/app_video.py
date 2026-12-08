"""Video side of the demo screen: scenes, scale from one known length, planner verdict,
and (on the GPU machine) reconstruction of an uploaded video."""
from __future__ import annotations
import base64, json, os, subprocess, sys, tempfile, threading, time, uuid
from pathlib import Path as FsPath
import numpy as np

from .runner import ROOT

DATA = ROOT / "data"
SIGMA = 3.0      # cm of doubt on the room to spare, from the video-vs-tape comparisons
VIDEO_BIAS = 2.0  # cm taken off the room to spare on every video verdict: video read openings 2-3 cm too
                  # roomy against tape (Home 1 hallway) and against a depth-sensor scan (Room 2), Dec 2026
SERIOUS = ("goes back over the same ground", "floor is out of view", "map changes by several", "could not be mapped", "disagree by", "lens could not be pinned", "shut or moving")


def _unreliable(warnings) -> bool:
    """Problems that have produced wrong verdicts in our tests: answer 'cannot tell' instead."""
    return any(k in w for w in warnings for k in SERIOUS)
_scene_cache: dict = {}
_map_cache: dict = {}
_jobs: dict = {}
_lock = threading.Lock()


def scenes() -> list:
    out = scans()
    for f in sorted(DATA.rglob("route.json")):
        d = f.parent; rid = str(d.relative_to(DATA)).replace("\\", "/")
        r = json.loads(f.read_text()); done = sum((d / x["name"] / "scene.npz").exists() for x in r["sections"])
        if done == len(r["sections"]):
            out.append({"id": rid, "name": rid.replace("/", " / ") + f" (long route, {done} sections)", "scale": None, "auto": None, "route": True})
    for f in sorted(DATA.rglob("scene.npz")):
        d = f.parent; sid = str(d.relative_to(DATA)).replace("\\", "/")
        if (d.parent / "route.json").exists(): continue      # a section of a long route
        if d.name == "alt" or d.name.startswith("fixed_") or "variants" in d.relative_to(DATA).parts: continue      # second reconstructions and test runs are not scenes to pick
        sc = json.loads((d / "scale.json").read_text()) if (d / "scale.json").exists() else None
        au = json.loads((d / "auto_scale.json").read_text()) if (d / "auto_scale.json").exists() else None
        out.append({"id": sid, "name": sid.replace("/", " / "), "scale": sc, "auto": au})
    return out


def _dir(sid: str) -> FsPath:
    d = (DATA / sid).resolve()
    if DATA.resolve() not in d.parents or not (d / "scene.npz").exists():
        raise ValueError("unknown scene")
    return d


def _scene(sid: str):
    with _lock:
        if sid not in _scene_cache:
            if len(_scene_cache) >= 2: _scene_cache.clear()
            s = np.load(_dir(sid) / "scene.npz", allow_pickle=True)
            _scene_cache[sid] = {"images": s["images"], "pts3d": s["pts3d"], "valid": s["valid"]}
        return _scene_cache[sid]


def frame_jpeg(sid: str, view: int) -> bytes:
    import cv2
    im = _scene(sid)["images"]; view = max(0, min(len(im) - 1, view))
    ok, buf = cv2.imencode(".jpg", np.ascontiguousarray(im[view][:, :, ::-1]), [cv2.IMWRITE_JPEG_QUALITY, 88])
    return buf.tobytes()


def scene_info(sid: str) -> dict:
    im = _scene(sid)["images"]
    return {"views": int(len(im)), "width": int(im.shape[2]), "height": int(im.shape[1])}


def set_scale(sid: str, view: int, p1, p2, true_cm: float) -> dict:
    """Scale from one known length: two points clicked in a frame and their real distance."""
    s = _scene(sid); P, V = s["pts3d"][view], s["valid"][view]

    def pt(p):
        x, y = int(round(p[0])), int(round(p[1])); r = 3
        reg = P[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1][V[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1]]
        if len(reg) < 4: raise ValueError("no 3D data at that point; click on a solid surface")
        return np.median(reg, axis=0)

    raw = float(np.linalg.norm(pt(p1) - pt(p2)))
    if raw < 5 or true_cm <= 0: raise ValueError("points too close together")
    out = {"scale": true_cm / raw, "raw_cm": round(raw, 1), "true_cm": true_cm, "view": view, "p1": list(p1), "p2": list(p2)}
    (_dir(sid) / "scale.json").write_text(json.dumps(out))
    with _lock: _map_cache.pop(sid, None)
    return out


def scale_for(sid: str):
    """Scale to use: the user's known length if set, else automatic from door heads, else 1."""
    d = _dir(sid)
    if (d / "capture.json").exists():      # filmed in the phone app: the phone measured true size itself
        return 1.0, {"method": "phone", "confidence": "high", "scale_doubt": 0.01, "warnings": [], "checks": [],
                     "detail": "measured by the phone itself while filming (motion tracking and depth sensor)"}
    if (d / "scale.json").exists():
        j = json.loads((d / "scale.json").read_text())
        return j["scale"], {"method": "known length", "detail": f"a known length of {j['true_cm']} cm", "scale_doubt": 0.01}
    f = d / "auto_scale.json"
    from .recon.auto_scale import estimate, VERSION
    r = json.loads(f.read_text()) if f.exists() else None
    if r is None or r.get("v") != VERSION:           # missing, or made before the standard-size checks existed
        r = estimate(str(d)); f.write_text(json.dumps(r, default=float))
    if r.get("scale"):          # compare with the reference as it is now (it grows when measured home sizes are added)
        from .recon import us_home
        r["checks"] = us_home.scale_checks(r["scale"], r.get("door_head_raw"), r.get("ceiling_raw"), r.get("camera_height_raw"))
    if r.get("scale") and r.get("method") == "own size":
        return r["scale"], {"method": "own size", "confidence": "low", "warnings": [], "scale_doubt": 0.05, "checks": r.get("checks", []),
                            "detail": "the 3D reconstruction's own sense of size, because nothing on the route gave a sensible size when taken as a standard door"}
    if r.get("scale") and r.get("method") == "typical home sizes":
        return r["scale"], {"method": "typical sizes", "confidence": "low", "warnings": [], "scale_doubt": 0.05, "checks": r.get("checks", []),
                            "detail": "typical US ceiling and phone heights, because the walk passes through no door"}
    if r.get("scale"):
        n = r.get("n_doors", 1)
        warn = list(r.get("warnings", []))
        if abs(r["scale"] - 1.0) > 0.25:      # too far apart to be a door of standard height: more likely the wrong overhead feature was taken for one
            return 1.0, {"method": "own size", "confidence": "low", "scale_doubt": 0.10, "checks": r.get("checks", []),
                         "warnings": [f"What looked like a door head would make everything {abs(r['scale'] - 1) * 100:.0f}% {'smaller' if r['scale'] < 1 else 'larger'} than the 3D reconstruction's own size, which is too far apart to trust, so the reconstruction's own size is used. Measure one doorway with a tape and enter it to settle the size."],
                         "detail": "the 3D reconstruction's own sense of size, because the door-height reading was not believable here"}
        if abs(r["scale"] - 1.0) > 0.12:
            warn.append(f"the door-based size and the reconstruction's own size estimate disagree by {abs(r['scale'] - 1) * 100:.0f}%, so one of them is wrong (a non-standard door, or a poor reconstruction)")
        return r["scale"], {"method": "automatic", "confidence": "low" if warn else r.get("confidence"), "warnings": warn, "scale_doubt": 0.03 if warn else 0.01, "checks": r.get("checks", []),
                            "detail": f"{n} door opening{'s' if n != 1 else ''} the walk passes through, taken as the standard 203 cm tall"}
    return 1.0, {"method": "none", "detail": "no door was found to size the scene", "scale_doubt": 0.06}


def _lens(sid: str) -> dict:
    """What the lens check found for this scene (see recon/lens_fix.py); empty if it has not been run."""
    try: return json.loads((_dir(sid) / "lens.json").read_text())
    except Exception: return {}


def _video_lens(sid: str) -> dict:
    """The lens recorded in the video file for this scene, if the upload step found one."""
    try:
        d = _dir(sid)
        for base in (d, d.parent):
            for name in ("route.json", "route_single.json"):
                f = base / name
                if f.exists():
                    v = (json.loads(f.read_text()) or {}).get("lens")
                    if v: return v
    except Exception:
        pass
    return {}


def _marks(sid: str, m) -> list:
    """Landmarks along the walk, with doorway widths measured straight from the door jambs where that is steady,
    and m["shut"] set to the places where a door was shut or moving while filming."""
    if "_marks" not in m:
        from .recon import scene_planner as sp
        marks = sp.landmarks(m, m["cam"])
        if m.get("swept") is not None:          # a phone walk: measure each doorway squarely, not across the walking direction
            try: sp.refine_doorways(m, marks)
            except Exception: pass
        try:
            from .recon import door_check as dc
            m["shut"] = dc.review(_dir(sid), m, marks)
        except Exception:
            m["shut"] = []
        m["_marks"] = marks
    return m["_marks"]


def _doubt_floor() -> float:
    """The doubt on room to spare is never taken smaller than the error the fixed test set actually shows."""
    try: return float(json.loads((ROOT / "benchmark" / "video_calibration.json").read_text())["rms_error_cm"])
    except Exception: return 0.0


def confirm_door(sid: str, at_m: float, tape_cm: float) -> dict:
    """The user measured one doorway with a tape: use it as the known length for the whole scene."""
    from .recon import scene_planner as sp
    sc, how = scale_for(sid); m = sp.build_map(str(_dir(sid)), scale=sc)
    doors = [q for q in _marks(sid, m) if q.get("kind") == "doorway" and q.get("at_m") is not None]
    if not doors: raise ValueError("no doorway was found on this walk")
    q = min(doors, key=lambda z: abs(z["at_m"] - float(at_m))); tape_cm = float(tape_cm)
    if not 40 <= tape_cm <= 250: raise ValueError("enter the doorway width in centimetres")
    out = {"scale": float(sc * tape_cm / q["width"]), "true_cm": tape_cm, "from": f"doorway {q['at_m']:.1f} m along, read as {q['width']:.0f} cm before"}
    (_dir(sid) / "scale.json").write_text(json.dumps(out))
    with _lock: _map_cache.pop(sid, None)
    return out


def _precheck(sid: str) -> list:
    try:
        d = _dir(sid)
        for base in (d, d.parent):
            if (base / "precheck.json").exists(): return json.loads((base / "precheck.json").read_text()).get("notes", [])
    except Exception:
        pass
    return []


def _phone_height_gap(sid: str, sc_first: float, sc_second: float):
    """How far apart the two reconstructions put the height the phone was held at, as a fraction. It is one
    phone at one height, so this gap is a direct measure of how unsure the real-world size is."""
    try:
        d = _dir(sid); a = json.loads((d / "auto_scale.json").read_text()); b = json.loads((d / "alt" / "auto_scale.json").read_text())
        h1, h2 = a["camera_height_raw"] * sc_first, b["camera_height_raw"] * sc_second
        return abs(h1 / h2 - 1.0)
    except Exception:
        return None


def _doorways(m, dims, label, limit=6) -> list:
    """When the whole route cannot be judged: each doorway the walk passes, judged on its own from the
    reconstruction right around it, which holds up even when the rest of the video drifts."""
    from .recon import scene_planner as sp, tour_rooms as tr
    out = []
    doors = sorted([q for q in sp.landmarks(m, m["cam"]) if q["kind"] == "doorway" and q.get("at_m") is not None], key=lambda q: q["at_m"])
    doors = [q for q in doors if q["width"] <= 125.0]          # wider "openings" are usually a pan across a closet or a room, not a door
    for q in doors[:limit]:
        p = (tr.passage(m, q, {label: dims}) or {}).get(label)
        if not p or "side" not in p: continue
        if p["side"] <= -11.9 and q["width"] >= min(dims) + 25.0: continue      # reads as wide open yet fully blocked: the video contradicts itself here
        side = p["side"] - VIDEO_BIAS if -11.9 < p["side"] < 23.9 else p["side"]
        mg = side if p.get("head") is None else min(side, p["head"])
        out.append({"at_m": round(q["at_m"], 1), "width": round(q["width"]), "margin": round(float(mg), 1), "capped": bool(mg >= 21.9 or mg <= -11.9),
                    "call": "fits" if mg >= 3.0 else "no" if mg <= -3.0 else "unsure", "carried": p.get("carried")})
    return out


ALT_MODEL = "facebook/map-anything"      # the second reconstruction model (research licence, CC BY-NC 4.0: not for a commercial product as it stands)


def _second_reading(sid: str, dims, carriers) -> dict | None:
    """The same question asked of the second, independent 3D reconstruction of the same frames (in <scene>/alt), if there is one.
    Its real-world size comes from its own door heads; without doors it is not used."""
    from .recon import scene_planner as sp
    try:
        d = _dir(sid) / "alt"
        if not (d / "scene.npz").exists(): return None
        lens = _lens(sid)
        if lens.get("second_unsteady"): return {"used": False, "why": "its estimate of the camera lens was unsteady, so the steadier reconstruction is used alone"}
        sc, how = scale_for(f"{sid}/alt")
        if how["method"] not in ("automatic", "known length", "own size"): return {"used": False, "why": "no door was found in it to set its size"}
        key = f"{sid}/alt"
        with _lock: m = _map_cache.get(key)
        if m is None or m.get("_scale") != sc:
            m = sp.build_map(str(d), scale=sc); m["_scale"] = sc
            with _lock: _map_cache[key] = m
        m["carriers"] = bool(carriers)
        side, (foot, up_dim) = sp.room_to_spare(m, dims)
        head = sp.head_margin(m, foot, up_dim) if side > 0 else 30.0
        return {"used": True, "side": float(side), "head": float(head), "scale": float(sc), "scale_warnings": list(how.get("warnings", [])),
                "own_size_off_pct": round((sc - 1) * 100, 1), "capture_warnings": sp.capture_warnings(m)}
    except Exception as e:
        return {"used": False, "why": f"it could not be read ({type(e).__name__})"}


def check(sid: str, dims, label="Item", carriers=True, scale_override=None, kind=None, diag=None) -> dict:
    from scipy.stats import norm
    from .recon import scene_planner as sp
    d = _dir(sid)
    sc, how = scale_for(sid)
    if scale_override is not None: sc, how = scale_override
    with _lock: m = _map_cache.get(sid)
    if m is None or m.get("_scale") != sc:
        m = sp.build_map(str(d), scale=sc); m["_scale"] = sc
        with _lock: _map_cache[sid] = m
    dims = [float(x) for x in dims]
    m["carriers"] = bool(carriers)
    side, (foot, up_dim) = sp.room_to_spare(m, dims)
    raw_side = side
    head = sp.head_margin(m, foot, up_dim) if side > 0 else 30.0
    # a second, independent reconstruction of the same frames: use the tighter of the two readings, and
    # treat the gap between them as doubt (two models that agree are more believable than either alone)
    second = _second_reading(sid, dims, carriers)
    first_side, model_gap = float(raw_side), None
    if second and second.get("used"):
        in_range = lambda x: -11.9 < x < 23.9      # noqa: E731   outside this the planner only says "plenty" or "far too big"
        if in_range(raw_side) or in_range(second["side"]):
            model_gap = abs(min(raw_side, 23.9) - min(second["side"], 23.9)) if raw_side > -11.9 and second["side"] > -11.9 else None
        side = min(raw_side, second["side"]); head = min(head, second["head"])
        second["tighter"] = bool(second["side"] < raw_side - 0.05)
        gap_h = _phone_height_gap(sid, sc, second["scale"])
        if gap_h is not None:                      # the size cues disagree by this much: let the doubt on size reflect it
            how = dict(how, scale_doubt=max(how.get("scale_doubt", 0.01), 0.5 * gap_h), size_cues_gap_pct=round(gap_h * 100, 1))
    raw_used = side
    if -11.9 < side < 23.9: side = side - VIDEO_BIAS      # caution correction (see VIDEO_BIAS)
    mg = min(side, head)
    # doubt on the room to spare: how much the answer moves when the map is rebuilt from
    # different parts of the video, plus about 1% scale doubt, plus a 1.5 cm floor
    n_views = len(_scene(sid)["images"]); rng = np.random.default_rng(0); reps = []
    if -11.9 < raw_side < 23.9:
        for _ in range(4):
            vs = np.sort(rng.choice(n_views, max(8, int(0.7 * n_views)), replace=False))
            mi = sp.build_map(str(d), scale=sc, views=vs); mi["carriers"] = bool(carriers)
            reps.append(sp.side_margin(mi, foot, up_dim, tol=1.5, n_theta=36))
    spread = float(np.std(reps, ddof=1)) if len(reps) > 1 else 0.0
    half_gap = (min(foot) + 2 * max(side, 0.0)) / 2.0                       # a scale error moves the walls by this fraction
    sigma = float(np.sqrt(spread ** 2 + (how.get("scale_doubt", 0.01) * half_gap) ** 2 + 1.5 ** 2 + ((model_gap or 0.0) / 2.0) ** 2))
    sigma = max(sigma, _doubt_floor())
    if head < side: sigma = max(sigma, 3.0)   # door heads are read less precisely than walls, and may not be exactly standard
    p = float(norm.cdf(mg / sigma))
    verdict = "fits" if p >= 0.9 else "no" if p <= 0.1 else "unsure"
    g_spot = min(raw_side, head)        # the tight spot is located on the first reconstruction, which the pictures are drawn from
    # an item that does not fit is shown at the place that decides the answer (the narrowest for it), not merely the first place it sticks;
    # only when it is too big by more than can be measured (-12) is it shown where it first gets stuck
    spot = sp.tight_spot(m, foot, up_dim, grow=(g_spot + 2.0 if g_spot > -11.9 else 0.0) if g_spot < 0 else (g_spot + 2.0 if g_spot < 23.9 else 26.0))
    # is the tight spot at a doorway? then taking the door off its hinges is worth mentioning
    door_hint = False
    try:
        au = json.loads((d / "auto_scale.json").read_text()) if (d / "auto_scale.json").exists() else {}
        if spot and spot.get("at_m") is not None:
            door_hint = any(dd.get("is_door", True) and abs(dd["s"] * sc / 100.0 - spot["at_m"]) < 0.9 for dd in au.get("doors", []))
    except Exception:
        pass
    tmp = os.path.join(tempfile.gettempdir(), f"wif_{uuid.uuid4().hex}.png")
    sp.save_png(m, sp.blocked_for_height(m, up_dim + 3.0), tmp, spot)
    png = base64.b64encode(open(tmp, "rb").read()).decode(); os.remove(tmp)
    photo = None; steps_ = None; plan_ = None
    try:      # photo-like view from above, coloured from the video frames themselves
        from .recon import scan_map as sm
        S = _scene(sid); a_, b_, up_, floor_ = m["basis"]; st = 2
        V = S["valid"][:, ::st, ::st]; Pw = S["pts3d"][:, ::st, ::st][V].astype(np.float32) * m["scale"]; col = S["images"][:, ::st, ::st][V]
        hh_ = Pw @ up_.astype(np.float32) - floor_; kk = 2; pr = m["res"] / kk; ny_, nx_ = m["shape"]; PX, PY = nx_ * kk, ny_ * kk
        jx = ((Pw @ a_.astype(np.float32) - m["x0"]) / pr).astype(int); jy = ((Pw @ b_.astype(np.float32) - m["y0"]) / pr).astype(int)
        keep = (hh_ < 170.0) & (hh_ > -15.0) & (jx >= 0) & (jx < PX) & (jy >= 0) & (jy < PY)
        order = np.argsort(hh_[keep]); lin = (jy[keep] * PX + jx[keep])[order]
        plan = np.zeros((PY * PX, 3), np.uint8); seen = np.zeros(PY * PX, bool); plan[lin] = col[keep][order]; seen[lin] = True
        import cv2
        plan = plan.reshape(PY, PX, 3); seen = seen.reshape(PY, PX)
        for _ in range(2):
            filled = cv2.dilate(plan, np.ones((3, 3), np.uint8)); grow_ = cv2.dilate(seen.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
            plan[~seen & grow_] = filled[~seen & grow_]; seen = grow_
        plan[~seen] = (233, 236, 240)
        st0, go0 = sp.endpoints(m)
        ys, xs = np.where(seen); pad = 30; y0c, y1c, x0c, x1c = max(0, ys.min() - pad), ys.max() + pad, max(0, xs.min() - pad), xs.max() + pad
        mm = {"plan_rgb": plan[y0c:y1c, x0c:x1c], "plan_k": kk}
        sh = np.array([x0c / kk, y0c / kk])
        marks = _marks(sid, m); route_m_ = float(np.linalg.norm(np.diff(m["cam"], axis=0), axis=1).sum() * m["res"]) / 100
        steps_ = _steps(marks, route_m_, spot)
        plan_ = (mm, sh, st0, go0, marks)
    except Exception:
        plan_ = None
    c = m["cam"]; route = float(np.linalg.norm(np.diff(c, axis=0), axis=1).sum() * m["res"])
    st_, go_ = sp.endpoints(m)
    sv, ev = int(np.argmin(np.linalg.norm(c - st_, axis=1))), int(np.argmin(np.linalg.norm(c - go_, axis=1)))
    cw = sp.capture_warnings(m) + (["The map changes by several centimetres depending on which frames are used, so the video does not pin the walls down well."] if spread > 3.0 else []) + list(how.get("warnings", []))
    if model_gap is not None and model_gap > 8.0:
        cw.append(f"The two 3D reconstructions of this video disagree by {model_gap:.0f} cm on the room to spare, so at least one of them is wrong here. Measure the tightest spot with a tape.")
    elif model_gap is not None and model_gap > 4.0:
        cw.append(f"The two 3D reconstructions of this video differ by {model_gap:.0f} cm on the room to spare; the tighter one is used and the doubt is widened.")
    if m.get("swept") is not None:
        try: sp.display_path(m)          # the straightened line shown on the map and in the pictures
        except Exception: pass
    try: _marks(sid, m)
    except Exception: pass
    for z in m.get("shut", []):
        cw.append(f"A door was shut or moving while this was filmed, about {z['at_m']:.0f} m along the walk, so that opening cannot be measured. Open every door fully and film again.")
    try:
        pp = json.loads((d / "people.json").read_text()).get("main") or {}
        if pp.get("frames") and pp["frames_with_people"] / pp["frames"] > 0.10:
            cw.append(f"People are in view in {pp['frames_with_people']} of {pp['frames']} frames. They were taken out of the map, but they also hide the walls behind them, so film with nobody in view.")
    except Exception:
        pass
    vlens = _video_lens(sid)
    for note in _precheck(sid):
        if note not in cw and "does not say which lens" not in note: cw.append(note)
    lens = _lens(sid)
    if lens.get("both_unsteady"): cw.append("The camera lens could not be pinned down from this video, so sizes in it cannot be trusted. Film with the wide lens, steadily, with the floor in view.")
    man = None
    if kind == "sofa" and diag and verdict in ("no", "unsure"):
        # A sofa or armchair is not a solid box. Stood on end, its side profile is an L, and it can be hooked round a door
        # jamb: the doorway then only has to be wider than the "diagonal depth" the user measured. Walls still need the full profile.
        try:
            L_ = max(dims); prof = sorted(dims)[:2]; diag = float(diag)
            if 20 < diag < prof[0] and L_ <= 195:
                ms = float(sp.side_margin(m, (diag, prof[1]), L_, tol=1.5, n_theta=36)) - VIDEO_BIAS
                walls_ok = all(q.get("width", 999) >= prof[0] + 4 for q in _marks(sid, m) if q.get("kind") == "corridor" or q.get("by") == "walls")
                pm = float(norm.cdf(ms / max(sigma, 3.0)))
                man = {"margin": round(ms, 1), "p_fit": round(pm, 3), "walls_ok": bool(walls_ok), "on_end_height": L_, "diag": diag,
                       "how": f"Stand it on end ({L_:.0f} cm tall) and feed it round each door jamb back-first, so the doorway only has to clear its diagonal depth of {diag:.0f} cm."}
                if walls_ok and pm >= 0.9: verdict = "manoeuvre"
                elif walls_ok and pm > 0.1 and verdict == "no": verdict = "unsure"; p = pm
        except Exception:
            man = None
    phone = (d / "capture.json").exists()      # filmed in the phone app: depth is measured, so a stretch of unseen floor is a caution, not a reason to give up
    if _unreliable([w for w in cw if not (phone and "floor is out of view" in w)]): verdict = "bad_video"
    doorways = None
    if verdict == "bad_video":
        try: doorways = _doorways(m, dims, label or "Item")
        except Exception: doorways = None
    walk = None
    try:      # the route shown in the video's own frames, with the openings and the item drawn in
        from .recon import frame_views as fv
        walk = fv.walk(str(d), m, _marks(sid, m), spot, foot, up_dim, verdict, float(mg), st_, go_, label or "Your item")
    except Exception:
        walk = None
    try:      # the plan, drawn the same way as the pictures
        if plan_ is not None:
            from .recon import scan_map as sm
            mm, sh, st0, go0, marks = plan_; mv = lambda q: dict(q, x=q["x"] - sh[0], y=q["y"] - sh[1])   # noqa: E731
            info = _map_info(walk, foot, verdict, label, m["res"])
            info["pins"] = [mv(q) for q in info["pins"]]
            if info.get("item"): info["item"] = mv(info["item"])
            pic, _ = sm.picture(mm, (sp.display_path(m) if m.get("swept") is not None else m["cam"]) - sh, st0 - sh, go0 - sh, mv(spot) if spot else None, marks=[mv(x) for x in marks], info=info)
            photo = _jpg(pic)
    except Exception:
        photo = None
    try: ref = _reference(_marks(sid, m), spot, how.get("checks") or [])
    except Exception: ref = None
    return {"item": label, "dims": dims, "verdict": verdict, "p_fit": round(p, 3), "margin": round(float(mg), 1), "start_view": sv, "end_view": ev, "walk": walk, "reference": ref,
            "side_margin": round(float(side), 1), "head_margin": round(float(head), 1), "limited_by": "height" if head < side else "width",
            "capture_warnings": cw,
            "doubt_cm": round(sigma, 1), "map_spread_cm": round(spread, 1), "resample_margins": [round(float(x), 1) for x in reps],
            "capped": bool(mg >= 23.9 or mg <= -11.9), "carried_height": up_dim, "footprint": list(foot), "carry": sp.describe_carry(dims, foot, up_dim),
            "scale": round(sc, 4), "scale_info": how, "scaled": how["method"] != "none",
            "spot": spot, "spot_is_door": door_hint, "carriers": bool(carriers), "bias_cm": VIDEO_BIAS,
            "doorways": doorways, "lens": lens or None, "video_lens": vlens or None, "manoeuvre": man, "kind": kind,
            "door_list": [{"at_m": round(q["at_m"], 1), "width": round(q["width"], 1), "from": q.get("width_from", "map")} for q in m.get("_marks", []) if q.get("kind") == "doorway" and q.get("at_m") is not None],
            "two_models": None if not second else dict(used=second.get("used", False), why=second.get("why"), first=round(first_side - VIDEO_BIAS, 1) if -11.9 < first_side < 23.9 else round(first_side, 1),
                                                       second=(round(second["side"] - VIDEO_BIAS, 1) if -11.9 < second["side"] < 23.9 else round(second["side"], 1)) if second.get("used") else None,
                                                       gap=None if model_gap is None else round(model_gap, 1), tighter="second" if second.get("tighter") else "first",
                                                       second_own_size_off_pct=second.get("own_size_off_pct"), first_own_size_off_pct=round((sc - 1) * 100, 1) if how.get("method") == "automatic" else None), "map_jpg": photo, "steps": steps_, "route_m": round(route / 100, 1), "map_png": png}


def _steps(marks, route_m, spot=None):
    """Plain-word list of what the item passes, in order, and name the doorway nearest the end."""
    on = sorted([dict(x) for x in marks if x.get("at_m") is not None], key=lambda x: x["at_m"])
    doors = [x for x in on if x["kind"] == "doorway" and x.get("by") != "walls"]
    if doors:
        last = doors[-1]
        if route_m - last["at_m"] < 4.0:
            for x in marks:
                if x.get("at_m") == last["at_m"] and x["kind"] == "doorway": x["text"] = x["text"].replace("DOORWAY", "ROOM ENTRANCE")
            last["text"] = last["text"].replace("DOORWAY", "ROOM ENTRANCE")
    out = [{"at_m": 0.0, "text": "Start"}]
    for x in on:
        t = x["text"].replace("  ", ", ").capitalize()
        out.append({"at_m": round(x["at_m"], 1), "text": t, "tight": bool(spot and spot.get("at_m") is not None and abs(spot["at_m"] - x["at_m"]) < 0.8)})
    out.append({"at_m": round(route_m, 1), "text": "End"})
    return out


def _title(sid: str) -> str:
    stem = FsPath(sid).stem.lower()
    for key, name in (("park", "PARKING WAY"), ("stair", "STAIRWAY"), ("room1", "ROOM 1"), ("room2", "ROOM 2"), ("room", "ROOM")):
        if key in stem.replace(" ", "").replace("_", ""): return name
    return FsPath(sid).stem.upper()


def _reference(marks, spot, checks):
    """How the reconstruction compares with standard US home sizes."""
    from .recon import us_home
    places = us_home.check_places(marks, spot.get("at_m") if spot else None)
    return {"scale": checks, "places": places, "summary": us_home.summary(checks, places), "source": us_home.source_text()}


def _map_info(walk, foot, verdict, label, res):
    """What the plan should show besides the route: numbered pins and the item drawn to scale."""
    info = {"res": res, "band_cm": float(min(foot)), "pins": [{"n": i + 1, "x": c["pin"][0], "y": c["pin"][1]} for i, c in enumerate(walk or [])]}
    col = (50, 150, 60) if verdict == "fits" else (200, 50, 40) if verdict == "no" else (220, 160, 0)
    for c in (walk or []):
        if c.get("box"): info["item"] = dict(c["box"], foot=list(foot), colour=col, text=f"{label or 'Your item'}: {c['room']}")
    return info


# ---------------------------------------------------------------- depth-sensor scans
SCAN_EXT = (".glb", ".gltf")
_scan_cache: dict = {}


def scans() -> list:
    out = []
    for f in sorted(DATA.rglob("*")):
        if f.suffix.lower() in SCAN_EXT and f.is_file():
            sid = str(f.relative_to(DATA)).replace("\\", "/")
            out.append({"id": sid, "name": sid.replace("/", " / ") + " (depth-sensor scan)", "scan": True, "scale": None, "auto": None})
    return out


def _scan(sid: str):
    f = (DATA / sid).resolve()
    if DATA.resolve() not in f.parents or f.suffix.lower() not in SCAN_EXT or not f.exists(): raise ValueError("unknown scan")
    with _lock: m = _scan_cache.get(sid)
    if m is None:
        from .recon import scan_map as sm
        m = sm.build_map(str(f))
        with _lock:
            if len(_scan_cache) >= 2: _scan_cache.clear()
            _scan_cache[sid] = m
    return m


def _png(arr) -> str:
    import cv2
    ok, buf = cv2.imencode(".png", arr); return base64.b64encode(buf.tobytes()).decode()


def _jpg(arr) -> str:
    import cv2
    ok, buf = cv2.imencode(".jpg", arr, [cv2.IMWRITE_JPEG_QUALITY, 88]); return base64.b64encode(buf.tobytes()).decode()


def scan_preview(sid: str) -> dict:
    """Photo-like view of the scan from above, for picking the start and end of the route."""
    from .recon import scan_map as sm
    from .recon import scene_planner as sp
    m = _scan(sid); img, k = sm.picture(m, marks=sp.landmarks(m), title=_title(sid), max_side=820)      # shown close to full size, so the labels stay readable
    return {"jpg": _jpg(img), "width": int(img.shape[1]), "height": int(img.shape[0]), "px_per_cell": k, "cm_per_cell": m["res"],
            "size_m": m["size_m"], "top_cm": round(m["height_cm"]), "warnings": _scan_warnings(m)}


def scan_look(sid: str, x: float, y: float, tx=None, ty=None) -> bytes:
    """What a person standing at map cell (x, y) of the scan would see, looking towards cell (tx, ty)
    or, with no target, the most open way."""
    import cv2
    from .recon import frame_views as fv
    m = dict(_scan(sid)); m["cam"] = np.array([[x, y], [x + 1, y]], float)
    img = fv.ScanScene(m).look([x, y], None if tx is None else [tx, ty])
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88])
    return buf.tobytes()


def scan_route(sid: str, start, goal, band_cm=None) -> dict:
    """The route between two clicked points, drawn on the picker's own picture (same size, so clicks still line up)."""
    from .recon import scene_planner as sp, scan_map as sm
    m = dict(_scan(sid)); b150 = sp.blocked_for_height(m, 150.0)
    for name, p in (("start", start), ("end", goal)):
        x, y = int(p[0]), int(p[1])
        if not (0 <= x < b150.shape[1] and 0 <= y < b150.shape[0]) or b150[y, x]:
            raise ValueError(f"the {name} point is not on open floor; click on the floor, away from walls and furniture")
    sm.set_route(m, start, goal, b150)
    try:      # remember the marked walk next to the scan, in centimetres in the scan's own axes, so videos of the same walk can be lined up with it
        cm_ = lambda q: [float(m["x0"] + q[0] * m["res"]), float(m["y0"] + q[1] * m["res"])]
        f = _dir(sid) if False else (DATA / sid)
        f.with_name(f.name + ".marks.json").write_text(json.dumps({"scan": sid, "start_cell": list(map(float, start)), "end_cell": list(map(float, goal)), "start_cm": cm_(start), "end_cm": cm_(goal),
                                                                   "route_cm": [cm_(q) for q in m["cam"][:: max(1, len(m["cam"]) // 200)]], "saved": time.strftime("%Y-%m-%d %H:%M")}))
    except Exception:
        pass
    c = m["cam"]; route = float(np.linalg.norm(np.diff(c, axis=0), axis=1).sum() * m["res"]) / 100
    direct = float(np.linalg.norm(np.array(goal, float) - np.array(start, float)) * m["res"]) / 100
    marks = sp.landmarks(m, m["cam"]); steps = _steps(marks, route, None)
    pic, _ = sm.picture(m, m["cam"], start, goal, None, marks=marks, title=_title(sid), max_side=820,
                        info={"res": m["res"], "band_cm": band_cm, "legend": False})
    return {"jpg": _jpg(pic), "route_m": round(route, 1), "steps": steps, "connected": bool(route > 0 and len(c) != 60 or route <= direct * 1.02 + 0.3)}


def _scan_warnings(m) -> list:
    w = []
    if m["height_cm"] > 420:
        w.append(f"This scan reaches {m['height_cm'] / 100:.1f} m above its lowest floor, so it covers more than one level. Only routes on the lowest level can be checked; stairs are not handled.")
    return w


def check_scan(sid: str, dims, label, carriers, start, goal) -> dict:
    from scipy.stats import norm
    from .recon import scene_planner as sp, scan_map as sm
    m = dict(_scan(sid)); dims = [float(x) for x in dims]
    b150 = sp.blocked_for_height(m, 150.0)
    for name, p in (("start", start), ("end", goal)):
        x, y = int(p[0]), int(p[1])
        if not (0 <= x < b150.shape[1] and 0 <= y < b150.shape[0]) or b150[y, x]:
            raise ValueError(f"the {name} point is not on open floor; click on a light area of the map")
    sm.set_route(m, start, goal, b150); m["carriers"] = bool(carriers)
    side, (foot, up_dim) = sp.room_to_spare(m, dims)
    head = sp.head_margin(m, foot, up_dim) if side > 0 else 30.0
    mg = min(side, head); sigma = 2.0 if head >= side else 3.0      # depth sensors are good to about 1-2 cm
    notes = _scan_warnings(m)
    p = float(norm.cdf(mg / sigma)); verdict = "fits" if p >= 0.9 else "no" if p <= 0.1 else "unsure"
    spot = sp.tight_spot(m, foot, up_dim, grow=0.0 if mg < 0 else (mg + 2.0 if mg < 23.9 else 26.0))
    if spot and spot.get("at_start") and mg < 0:
        # the item cannot even be set down near the start point: that says nothing about the route
        verdict = "bad_video"
        notes.append("The item does not fit in the space around the start point you clicked, so the route itself was not tested. Click a start point in a more open area, at least a metre from any wall, and check again.")
    c = m["cam"]; route = float(np.linalg.norm(np.diff(c, axis=0), axis=1).sum() * m["res"])
    marks = sp.landmarks(m, m["cam"]); steps = _steps(marks, route / 100, spot)
    walk = None
    try:      # eye-level pictures drawn from the scan, with the openings and the item drawn in
        from .recon import frame_views as fv
        walk = fv.walk(fv.ScanScene(m), m, marks, None if (spot and spot.get("at_start") and mg < 0) else spot, foot, up_dim, verdict, float(mg),
                       np.array(start, float), np.array(goal, float), label or "Your item")
    except Exception:
        walk = None
    pic, _ = sm.picture(m, m["cam"], start, goal, spot if not (spot and spot.get("at_start")) else None, marks=marks, title=_title(sid),
                        info=_map_info(walk, foot, verdict, label, m["res"]))
    try: ref = _reference(marks, spot, [])
    except Exception: ref = None
    return {"item": label, "walk": walk, "reference": ref, "dims": dims, "verdict": verdict, "p_fit": round(p, 3), "margin": round(float(mg), 1),
            "side_margin": round(float(side), 1), "head_margin": round(float(head), 1), "limited_by": "height" if head < side else "width",
            "capture_warnings": notes, "doubt_cm": sigma, "capped": bool(mg >= 23.9 or mg <= -11.9), "carried_height": up_dim,
            "footprint": list(foot), "carry": sp.describe_carry(dims, foot, up_dim), "scale": 1.0,
            "scale_info": {"method": "scan", "detail": "the phone's depth sensor, which measures real distance", "warnings": []}, "scaled": True,
            "spot": spot, "spot_is_door": False, "carriers": bool(carriers), "route_m": round(route / 100, 1), "map_jpg": _jpg(pic), "steps": steps, "is_scan": True}


# ---------------------------------------------------------------- long routes
def _rel_scale(da, db, slots_a, slots_b):
    """true-size ratio S_b / S_a from the camera positions of frames both sections share."""
    shared = sorted(set(slots_a) & set(slots_b))
    if len(shared) < 4: return None
    ca = np.load(da / "scene.npz", allow_pickle=True)["poses"][[slots_a.index(x) for x in shared], :3, 3]
    cb = np.load(db / "scene.npz", allow_pickle=True)["poses"][[slots_b.index(x) for x in shared], :3, 3]
    ia, ib = np.triu_indices(len(shared), 1)
    la = np.linalg.norm(ca[ia] - ca[ib], axis=1); lb = np.linalg.norm(cb[ia] - cb[ib], axis=1)
    ok = (la > 25) & (lb > 25)
    return float(np.median(la[ok] / lb[ok])) if ok.sum() >= 3 else None


def route_scales(rid: str):
    """Real-world scale for every section: door-based where a door is passed, carried
    over to neighbours through the frames they share."""
    d = (DATA / rid).resolve(); r = json.loads((d / "route.json").read_text()); secs = r["sections"]
    own = []; hows = []; raw = []
    for x in secs:
        sc, how = scale_for(f"{rid}/{x['name']}"); hows.append((sc, how))
        try: aj = json.loads((d / x["name"] / "auto_scale.json").read_text())
        except Exception: aj = {}
        raw.append((aj.get("camera_height_raw"), aj.get("ceiling_raw")))
        own.append(sc if how["method"] not in ("none", "typical sizes", "own size") and not how.get("warnings") else None)   # a section with no door takes its size from its neighbours
    rel = [_rel_scale(d / secs[k]["name"], d / secs[k + 1]["name"], secs[k]["slots"], secs[k + 1]["slots"]) for k in range(len(secs) - 1)]
    # The shared frames sit at the very end of one section and the very start of the next, where a reconstruction is
    # weakest, so that ratio can be badly off. The phone is held at one height all the way, which gives a second
    # estimate of the same ratio; when the two disagree by more than 20%, the phone-height one is used.
    for k in range(len(rel)):
        ha, hb = raw[k][0], raw[k + 1][0]
        if ha and hb and 60 < ha < 260 and 60 < hb < 260:
            by_height = float(ha / hb)
            if rel[k] is None or abs(rel[k] / by_height - 1) > 0.20: rel[k] = by_height
    out = []
    for k in range(len(secs)):
        cands = []
        for a in range(len(secs)):                      # carry scale from every anchor section a to section k
            if own[a] is None: continue
            sc, ok = own[a], True
            step = 1 if k > a else -1
            for j in range(a, k, step):
                rr = rel[j] if step == 1 else rel[j - 1]
                if rr is None: ok = False; break
                sc = sc * rr if step == 1 else sc / rr
            if ok: cands.append((abs(k - a), sc))
        if cands:
            near = min(c[0] for c in cands); sc = float(np.median([c[1] for c in cands if c[0] == near]))
            how = {"method": "automatic", "scale_doubt": 0.01 + 0.01 * near, "warnings": [],
                   "detail": "the doors in this section" if near == 0 else f"doors {near} section{'s' if near > 1 else ''} away, carried over through shared frames"}
        else:
            sc, how = 1.0, {"method": "none", "scale_doubt": 0.06, "detail": "no door anywhere on the route", "warnings": []}
        if own[k] is None and hows[k][1].get("method") == "own size":
            # a size carried over from a neighbour must still make sense here; if it does not, this section's own does
            from .recon import us_home
            sane = all(c["ok"] for c in us_home.scale_checks(sc, None, raw[k][1], raw[k][0])) if cands else False
            if not sane: sc, how = hows[k]
        out.append((sc, how))
    return secs, out, own, rel


def check_route(rid: str, dims, label="Item", carriers=True, kind=None, diag=None) -> dict:
    secs, scales, own, rel = route_scales(rid)
    rows, results = [], []
    failed = []
    for x, (sc, how) in zip(secs, scales):
        try:
            c = check(f"{rid}/{x['name']}", dims, label, carriers, scale_override=(sc, how), kind=kind, diag=diag)
        except Exception as e:      # a section the software could not map: no answer for it, and say so
            failed.append(f"{x['name'].replace('sec', 'Section ')} could not be mapped ({e}).")
            rows.append({"name": x["name"], "verdict": "unsure", "p_fit": 0.5, "margin": 0.0, "capped": False, "limited_by": "not mapped",
                         "scale": sc, "scale_from": how["detail"], "warnings": [str(e)]})
            continue
        c["_sec"] = x["name"]; results.append(c)
        rows.append({"name": x["name"], "verdict": c["verdict"], "p_fit": c["p_fit"], "margin": c["margin"], "capped": c["capped"],
                     "limited_by": c["limited_by"], "scale": c["scale"], "scale_from": how["detail"], "warnings": c["capture_warnings"]})
    if not results: raise ValueError("no part of this video could be mapped: " + " ".join(failed))
    worst = int(np.argmin([c["margin"] for c in results])); w = dict(results[worst])
    hooked = any(c["verdict"] == "manoeuvre" for c in results) and all(c["verdict"] in ("fits", "manoeuvre") for c in results)
    p = float(np.prod([(c["manoeuvre"]["p_fit"] if c["verdict"] == "manoeuvre" else c["p_fit"]) for c in results])) if hooked else float(np.prod([c["p_fit"] for c in results]))
    if failed: p = min(p, 0.5)      # an unmapped stretch means we cannot say it fits
    bad_rel = [r for r in rel if r is not None and not 0.75 <= r <= 1.33]
    if bad_rel: failed.append(f"Neighbouring sections disagree about size by up to {max(abs(r - 1) for r in bad_rel) * 100:.0f}%, so they could not be mapped consistently.")
    all_warn = failed + sorted({x for c in results for x in c["capture_warnings"]})
    w.update(p_fit=round(p, 3), verdict="bad_video" if _unreliable(all_warn) else "manoeuvre" if hooked and not failed and p >= 0.9 else "fits" if p >= 0.9 else "no" if p <= 0.1 else "unsure", sections=rows,
             worst_section=results[worst].get("_sec"), frame_scene=f"{rid}/{results[worst].get('_sec')}",
             route_m=round(sum(c["route_m"] for c in results) * len({t for x in secs for t in x["slots"]}) / sum(len(x["slots"]) for x in secs), 1),
             capture_warnings=all_warn, manoeuvre=next((c["manoeuvre"] for c in results if c["verdict"] == "manoeuvre"), None) if hooked else None)
    # the whole route in pictures: every section's cards in order, the item drawn only in the tightest section
    cards = []
    for k, c in enumerate(results):
        for cd in (c.get("walk") or []):
            if cd["kind"] == "start" and k > 0 and "+" not in cd["title"]: continue
            if cd["kind"] == "end" and k < len(results) - 1: continue
            cards.append(dict(cd, tight=cd["tight"] and k == worst, section=c.get("_sec")))
    w["walk"] = cards or None
    dw = [dict(q, section=c.get("_sec")) for c in results for q in (c.get("doorways") or [])]
    w["doorways"] = dw or None
    return w


# ---------------------------------------------------------------- upload + reconstruction
def start_job(filename: str, data: bytes) -> str:
    stem = "".join(ch if ch.isalnum() else "_" for ch in FsPath(filename).stem)[:40] or "video"
    sid = f"uploads/{stem}_{time.strftime('%m%d_%H%M%S')}"
    d = DATA / sid; d.mkdir(parents=True, exist_ok=True)
    src = d / ("source" + FsPath(filename).suffix.lower()); src.write_bytes(data)
    job = uuid.uuid4().hex[:10]
    _jobs[job] = {"state": "running", "step": "Picking sharp frames", "scene": sid, "log": ""}

    def run():
        j = _jobs[job]
        try:
            j["step"] = "Picking sharp frames"
            r = subprocess.run([sys.executable, "-m", "willitfit.recon.sections", str(src), str(d)], cwd=str(ROOT), capture_output=True, text=True)
            j["log"] = (r.stdout + r.stderr)[-1500:]
            if r.returncode != 0: raise RuntimeError("Picking frames failed")
            rj = json.loads((d / "route.json").read_text()); secs = rj["sections"]
            try:
                from .recon import precheck
                j["notes"] = precheck.run(d).get("notes", [])      # advice on the filming, shown while the slow part runs
            except Exception:
                j["notes"] = []
            fxf = (rj.get("lens") or {}).get("fx_fraction"); lens_arg = ["--fx-fraction", str(fxf)] if fxf else []      # lens read from the video file, when it has one
            for k, x in enumerate(secs):
                j["step"] = f"Rebuilding the space in 3D, part {k + 1} of {len(secs)} (about half a minute each on the graphics card)"
                r = subprocess.run([sys.executable, "-m", "willitfit.recon.run_mapanything", str(d / x["name"] / "frames"), str(d / x["name"])] + lens_arg, cwd=str(ROOT), capture_output=True, text=True)
                j["log"] = (r.stdout + r.stderr)[-1500:]
                if r.returncode != 0: raise RuntimeError("3D rebuild failed")
                j["step"] = f"Rebuilding it a second way to cross-check, part {k + 1} of {len(secs)}"
                r2 = subprocess.run([sys.executable, "-m", "willitfit.recon.run_mapanything", str(d / x["name"] / "frames"), str(d / x["name"] / "alt"), "--model", ALT_MODEL] + lens_arg,
                                    cwd=str(ROOT), capture_output=True, text=True)      # if this fails the check simply runs on one reconstruction
                j["step"] = f"Checking the camera lens, part {k + 1} of {len(secs)}"
                subprocess.run([sys.executable, "-m", "willitfit.recon.lens_fix", str(d / x["name"])], cwd=str(ROOT), capture_output=True, text=True)
                j["step"] = f"Looking for people in the frames, part {k + 1} of {len(secs)}"
                subprocess.run([sys.executable, "-m", "willitfit.recon.people_mask", "scene", str(d / x["name"])], cwd=str(ROOT), capture_output=True, text=True)
            if len(secs) == 1:      # a short video is an ordinary single scene
                (d / "route.json").rename(d / "route_single.json"); j["scene"] = f"{sid}/sec0"
            j["state"] = "done"
        except Exception as e:
            j["state"] = "error"; j["step"] = f"{e}"
    threading.Thread(target=run, daemon=True).start()
    return job


def job(job_id: str) -> dict:
    return _jobs.get(job_id, {"state": "error", "step": "unknown job"})
