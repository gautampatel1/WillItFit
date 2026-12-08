"""WillItFit demo screen: a small local web app over the fit engine.

    python -m willitfit.app            (then open http://127.0.0.1:8000)

Standard library only (plus the engine's numpy/scipy). Nothing leaves this computer.
"""

from __future__ import annotations

import csv
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path as FsPath

import numpy as np

from . import baselines
from .geometry import Box, Measurement, Path
from .runner import ROOT, build_path, load_products, load_tape
from .uncertainty import clearance_margin, probability_of_fit, rank_measurements

PATHS_DIR = ROOT / "benchmark" / "paths"
PAGE = ROOT / "app" / "index.html"
SURE = 0.90          # answer "fits" at or above this, "will not fit" at or below 1 - SURE
_cache: dict = {}
_lock = threading.Lock()


def path_specs() -> dict:
    out = {}
    for f in sorted(PATHS_DIR.glob("*.json")):
        if f.stem.startswith("EXAMPLE") or f.stem.endswith("_worstcase"):
            continue
        spec = json.loads(f.read_text())
        out[f.stem] = spec
    return out


def meta() -> dict:
    prods = [{"id": r["product_id"], "name": r["product_name"], "category": r["category"],
              "length": float(r["length_cm"]), "depth": float(r["depth_cm"]),
              "height": float(r["height_cm"])} for r, _, _ in load_products()]
    paths = [{"id": k, "title": s.get("title", k), "description": s.get("description", ""),
              "n_segments": len(s["segments"])} for k, s in path_specs().items()]
    trials = list(csv.DictReader(open(ROOT / "benchmark" / "trials.csv")))
    return {"products": prods, "paths": paths, "trials": trials, "sure": SURE}


def _pretty(ref: str) -> str:
    pid, _, meas = ref.partition(".")
    return f"{pid.replace('_', ' ')}: {meas.replace('_', ' ')}"


def check(path_id: str, product: dict) -> dict:
    key = json.dumps([path_id, product], sort_keys=True)
    with _lock:
        if key in _cache:
            return _cache[key]
    spec = path_specs()[path_id]
    values = load_tape(spec["path_id"])
    path = build_path(spec, values)

    obj, diag, label = None, None, product.get("name") or "Custom item"
    if product.get("id"):
        for r, o, d in load_products():
            if r["product_id"] == product["id"]:
                obj, diag, label = o, d, r["product_name"]
    if obj is None:
        sd = float(product.get("sd", 0.7))
        obj = Box(Measurement(float(product["length"]), sd, "item.length"),
                  Measurement(float(product["depth"]), sd, "item.depth"),
                  Measurement(float(product["height"]), sd, "item.height"), name="item")

    slow_info: dict = {}
    pr = probability_of_fit(path, obj, n=6000, slow_info=slow_info)
    fast = [s for s in path.segments if not getattr(s, "slow", False)]
    margins = {name: info["margin"] for name, info in slow_info.items()}
    seg_rows = []
    for seg in path.segments:
        p = pr.get(f"P({seg.name})")
        m = margins.get(seg.name)
        if m is None:
            m = clearance_margin(Path([seg]), obj)
        seg_rows.append({"name": seg.name, "p": None if p is None else round(float(p), 3),
                         "margin": round(float(m), 1),
                         "kind": type(seg).__name__,
                         "measures": [{"name": _pretty(x.name), "value": round(x.mean, 1),
                                       "sd": round(x.sd, 2)} for x in seg.measurements()]})
    p_fit = float(pr["P(fit)"])
    tight = min(seg_rows, key=lambda r: (r["p"] if r["p"] is not None else 1.0, r["margin"]))
    margin = min(r["margin"] for r in seg_rows)

    if p_fit >= SURE:
        verdict = "fits"
    elif p_fit <= 1 - SURE:
        verdict = "no"
    else:
        verdict = "unsure"

    remeasure = []
    if verdict == "unsure":
        seg = next(s for s in path.segments if s.name == tight["name"])
        if getattr(seg, "slow", False):
            ms = [x for x in seg.measurements() if x.sd > 0]
            tot = sum(x.sd ** 2 for x in ms) or 1.0
            remeasure = [{"name": _pretty(x.name), "share": round(x.sd ** 2 / tot, 2),
                          "sd": round(x.sd, 2)} for x in sorted(ms, key=lambda x: -x.sd)][:3]
        elif fast:
            rk = rank_measurements(Path(fast), obj, n=3000)[:3]
            remeasure = [{"name": _pretty(r["measurement"]), "share": round(r["share"], 2),
                          "sd": round(r["sd_cm"], 2)} for r in rk if r["share"] > 0.02]

    out = {"path": spec.get("title", path_id), "item": label,
           "dims": [round(float(getattr(d, "mean", d)), 1) for d in (obj.length, obj.width, obj.height)]
           if isinstance(obj, Box) else None,
           "verdict": verdict, "p_fit": round(p_fit, 3), "margin": round(float(margin), 1),
           "tightest": tight["name"], "segments": seg_rows, "remeasure": remeasure,
           "rule_of_thumb": bool(baselines.rule_of_thumb(path, obj, diag)),
           "exact_no_uncertainty": bool(baselines.deterministic(path, obj)),
           "source": "tape measurements"}
    with _lock:
        _cache[key] = out
    return out


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/api/meta":
            self._send(200, meta())
        elif self.path.startswith("/api/"):
            try:
                from urllib.parse import urlparse, parse_qs
                from . import app_video as av
                u = urlparse(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
                if u.path == "/api/capture/status":
                    from . import capture_api
                    self._send(200, capture_api.status("".join(ch for ch in q["id"] if ch.isalnum() or ch in "_-")))
                elif u.path == "/api/capture/wait":
                    from . import capture_api
                    self._send(200, capture_api.wait("".join(ch for ch in q["id"] if ch.isalnum() or ch in "_-"), q.get("item", "")))
                elif u.path == "/api/capture/file":
                    from . import capture_api
                    self._send(200, capture_api.file("".join(ch for ch in q["id"] if ch.isalnum() or ch in "_-"), q["name"]), "image/jpeg")
                elif u.path == "/api/scenes": self._send(200, av.scenes())
                elif u.path == "/api/scene": self._send(200, av.scene_info(q["id"]))
                elif u.path == "/api/frame": self._send(200, av.frame_jpeg(q["id"], int(q.get("view", 0))), "image/jpeg")
                elif u.path == "/api/job": self._send(200, av.job(q["id"]))
                elif u.path == "/api/scan_preview": self._send(200, av.scan_preview(q["id"]))
                elif u.path == "/api/scan_route": self._send(200, av.scan_route(q["id"], [float(q["x0"]), float(q["y0"])], [float(q["x1"]), float(q["y1"])], float(q["band"]) if "band" in q else None))
                elif u.path == "/api/scan_look": self._send(200, av.scan_look(q["id"], float(q["x"]), float(q["y"]), float(q["tx"]) if "tx" in q else None, float(q["ty"]) if "ty" in q else None), "image/jpeg")
                else: self._send(404, {"error": "not found"})
            except Exception as e:
                self._send(400, {"error": f"{type(e).__name__}: {e}"})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        try:
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if self.path == "/api/upload":
                from urllib.parse import unquote
                from . import app_video as av
                return self._send(200, {"job": av.start_job(unquote(self.headers.get("X-Filename", "video.mp4")), body)})
            if self.path.startswith("/api/capture/"):      # a walk filmed in the phone app arrives file by file
                from urllib.parse import parse_qs, urlparse
                from . import app_video as av
                u = urlparse(self.path); q = parse_qs(u.query); cid = "".join(ch for ch in q.get("id", [""])[0] if ch.isalnum() or ch in "_-")
                if not cid: return self._send(400, {"error": "no capture id"})
                root = (av.DATA / "captures" / cid).resolve()
                if u.path == "/api/capture/upload":
                    rel = q.get("path", [""])[0].replace("\\", "/"); dst = (root / rel).resolve()
                    if not rel or root not in dst.parents: return self._send(400, {"error": "bad path"})
                    dst.parent.mkdir(parents=True, exist_ok=True); dst.write_bytes(body); return self._send(200, {"ok": True, "bytes": len(body)})
                if u.path == "/api/capture/done":
                    from . import capture_api
                    root.mkdir(parents=True, exist_ok=True); (root / "received.txt").write_text("complete")
                    if q.get("hold"): return self._send(200, {"ok": True, "held": True})      # the app will ask for a check itself, with the item it has chosen
                    return self._send(200, capture_api.start(cid))
                if u.path == "/api/capture/check":          # same walk, a different item: body is {"name", "width_cm", "depth_cm", "height_cm"}
                    from . import capture_api
                    return self._send(200, capture_api.start(cid, json.loads(body or b"{}")))
                return self._send(404, {"error": "not found"})
            req = json.loads(body)
            if self.path == "/api/video_check":
                from . import app_video as av
                if str(req["scene"]).lower().endswith(av.SCAN_EXT):
                    return self._send(200, av.check_scan(req["scene"], req["dims"], req.get("label", "Item"), bool(req.get("carriers", True)), req["start"], req["goal"]))
                fn = av.check_route if (av.DATA / req["scene"] / "route.json").exists() else av.check
                return self._send(200, fn(req["scene"], req["dims"], req.get("label", "Item"), bool(req.get("carriers", True)), kind=req.get("kind") or None, diag=req.get("diag") or None))
            if self.path == "/api/confirm_door":
                from . import app_video as av
                return self._send(200, av.confirm_door(req["scene"], float(req["at_m"]), float(req["tape_cm"])))
            if self.path == "/api/scale":
                from . import app_video as av
                return self._send(200, av.set_scale(req["scene"], int(req["view"]), req["p1"], req["p2"], float(req["true_cm"])))
            if self.path != "/api/check":
                return self._send(404, {"error": "not found"})
            self._send(200, check(req["path"], req["product"]))
        except Exception as e:  # shown on the page
            self._send(400, {"error": f"{type(e).__name__}: {e}"})

    def log_message(self, *a):
        pass


def main(port: int = 8000, open_browser: bool = True):
    import os
    import socket
    phone = os.environ.get("WIF_PHONE") == "1"          # set by start_app_phone.bat: lets the phone app on the same Wi-Fi send walks here
    srv = ThreadingHTTPServer(("0.0.0.0" if phone else "127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}"
    print(f"WillItFit is running at {url}  (close this window to stop)")
    if phone:
        try:
            s_ = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s_.connect(("10.255.255.255", 1)); ip = s_.getsockname()[0]; s_.close()
            print(f"Phone app: enter  http://{ip}:{port}  as the computer's address (same Wi-Fi). Other devices on this Wi-Fi can reach it too.")
        except Exception:
            print("Phone app: could not work out this computer's Wi-Fi address; look it up in Windows network settings.")
    if open_browser and os.environ.get("WIF_NO_BROWSER") != "1":
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    srv.serve_forever()


if __name__ == "__main__":
    main()
