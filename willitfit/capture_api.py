"""What the phone app talks to. A walk arrives file by file (see app.py), then:
    start(id)          work out the answer in the background
    status(id)         where it has got to, and the answer when it is ready
    file(id, name)     one of the answer's pictures
Everything is kept under data/captures/<id>/.
"""
from __future__ import annotations

import base64
import json
import threading
import traceback
from pathlib import Path

HEADLINE = {"fits": "It fits", "manoeuvre": "It fits with a manoeuvre", "unsure": "Too close to call", "no": "It will not fit", "bad_video": "Cannot tell from this walk"}
_running = set(); _lock = threading.Lock()


def _dir(cid):
    from . import app_video as av
    return av.DATA / "captures" / cid


def _say(cid, **kw):
    f = _dir(cid) / "status.json"; cur = json.loads(f.read_text()) if f.exists() else {}
    cur.update(kw); f.write_text(json.dumps(cur))


def _work(cid, product=None):
    from . import app_video as av
    from .recon import capture_scene as cs
    d = _dir(cid)
    try:
        _say(cid, state="working", step="Building the 3D scene from the phone's depth")
        old = (d / "scene.npz").stat().st_mtime if (d / "scene.npz").exists() else 0
        info = cs.build(d, reuse=True)
        if (d / "scene.npz").stat().st_mtime != old:
            with av._lock: av._map_cache.pop(f"captures/{cid}", None)
        p = product or info.get("product") or {}
        dims = [float(p.get("width_cm") or 0), float(p.get("depth_cm") or 0), float(p.get("height_cm") or 0)]
        if min(dims) <= 0:
            _say(cid, state="needs_size", step="Enter the item's width, depth and height, then check again"); return
        _say(cid, state="working", step="Checking the route for your item")
        c = av.check(f"captures/{cid}", dims, p.get("name") or "Your item", True)
        pics = []; tag = _tag(p); pre = (tag + "_") if tag else ""      # pictures are kept per item, so one walk can hold several answers
        if c.get("map_jpg"): (d / f"{pre}map.jpg").write_bytes(base64.b64decode(c["map_jpg"]))
        for i, w in enumerate(c.get("walk") or []):
            if w.get("jpg"):
                (d / f"{pre}walk_{i}.jpg").write_bytes(base64.b64decode(w["jpg"])); pics.append({"name": f"{pre}walk_{i}.jpg", "tight": bool(w.get("tight")), "title": w.get("title") or ""})
        m = float(c["margin"]); v = c["verdict"]; item = p.get("name") or "Your item"
        if v == "bad_video": detail = "This walk could not be judged. " + " ".join(c.get("capture_warnings") or [])[:400]
        # room to spare is counted on EACH side of the item: 8 cm to spare means the gap is 16 cm wider than the item
        elif m >= 23.9: detail = f"{item}: more than 24 cm to spare on each side, all the way."
        elif m >= 0: detail = f"{item}: about {m:.0f} cm to spare on each side at the tightest spot."
        elif m <= -11.9: detail = f"{item}: too big by more than 12 cm on each side. It is far from fitting this way in."
        else: detail = f"{item}: too big by about {abs(m):.0f} cm on each side at the tightest spot. It would need to be about {2 * abs(m):.0f} cm narrower to pass."
        res = {"verdict": v, "headline": HEADLINE.get(v, v), "detail": detail, "room_to_spare_cm": round(m, 1), "doubt_cm": c.get("doubt_cm"),
               "confidence_pct": None if v == "bad_video" else round(float(c.get("p_fit") or 0) * 100), "carry": c.get("carry"), "route_m": c.get("route_m"),
               "steps": [{"at_m": s["at_m"], "text": s["text"], "tight": bool(s.get("tight"))} for s in c.get("steps") or []],
               "doorways": c.get("door_list") or [], "warnings": c.get("capture_warnings") or [], "pictures": pics, "map": f"{pre}map.jpg" if (d / f"{pre}map.jpg").exists() else None,
               "item": {"id": tag or None, "name": item, "width_cm": dims[0], "depth_cm": dims[1], "height_cm": dims[2]}, "walked_m": info.get("walked_m"), "frames": info.get("frames")}
        (d / "result.json").write_text(json.dumps(res, indent=1))
        if tag: (d / f"{tag}_result.json").write_text(json.dumps(res, indent=1))
        _say(cid, state="done", step="Done")
        try:          # after the answer is out: compare the phone's own 3D model with the depth map, for our own testing (mesh_check.json)
            from .recon import mesh_scene
            mesh_scene.compare(d, dims)
        except Exception:
            (d / "mesh_check_error.txt").write_text(traceback.format_exc())
    except Exception as e:
        (d / "error.txt").write_text(traceback.format_exc()); _say(cid, state="error", step=f"{type(e).__name__}: {e}")
    finally:
        with _lock: _running.discard(cid)


def _tag(product):
    return "".join(ch for ch in str((product or {}).get("item_id") or "") if ch.isalnum())[:40]


def wait(cid, item, seconds=540.0):
    """Hold the line until the answer for this item is ready (or something went wrong), then give it.
    The phone app asks this through a background download, which iPhone keeps running after the app is closed,
    so the person can be told the answer is ready."""
    import time
    d = _dir(cid); tag = _tag({"item_id": item}); end = time.time() + seconds
    while time.time() < end:
        f = d / f"{tag}_result.json"
        if tag and f.exists():
            try: return {"state": "done", "step": "Done", "result": json.loads(f.read_text())}
            except Exception: pass          # still being written
        s = status(cid)
        if s.get("state") in ("error", "unknown", "needs_size"): return {k: v for k, v in s.items() if k != "result"}
        time.sleep(1.0)
    return {"state": "working", "step": "Still working"}


def start(cid, product=None):
    d = _dir(cid)
    if not (d / "meta.json").exists(): return {"error": "this walk has not arrived"}
    with _lock:
        if cid in _running: return {"ok": True, "already": True}
        _running.add(cid)
    tag = _tag(product)
    if tag: (d / f"{tag}_result.json").unlink(missing_ok=True)          # so wait() only ever returns the answer to this request
    _say(cid, state="working", step="Starting")
    threading.Thread(target=_work, args=(cid, product), daemon=True).start(); return {"ok": True}


def status(cid):
    d = _dir(cid); f = d / "status.json"
    if not f.exists(): return {"state": "unknown", "step": "Nothing received for this walk yet"}
    s = json.loads(f.read_text())
    if s.get("state") == "done" and (d / "result.json").exists(): s["result"] = json.loads((d / "result.json").read_text())
    return s


def file(cid, name):
    f = (_dir(cid) / Path(name).name)
    if f.suffix.lower() != ".jpg" or not f.exists(): raise FileNotFoundError(name)
    return f.read_bytes()
