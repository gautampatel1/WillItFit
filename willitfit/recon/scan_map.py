"""Floor map straight from a depth-sensor scan (glTF / GLB mesh), no video reconstruction.

A phone with a depth sensor (LiDAR) exports the scanned space as a mesh in real units
(metres). We read the mesh, scatter points evenly over its triangles, find the floor,
and build the same plan-view map the video path uses. Scale is not estimated: it is
measured by the sensor.

    python -m willitfit.recon.scan_map SCAN.glb --png map.png
"""
from __future__ import annotations
import argparse, base64, json, os, struct
import numpy as np

_COMP = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_NUM = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def _read_gltf(path):
    with open(path, "rb") as f: head = f.read(12)
    if head[:4] == b"glTF":
        data = open(path, "rb").read(); off = 12; js = None; bins = []
        while off < len(data):
            ln, typ = struct.unpack_from("<II", data, off); chunk = data[off + 8: off + 8 + ln]; off += 8 + ln
            if typ == 0x4E4F534A: js = json.loads(chunk.decode("utf-8"))
            elif typ == 0x004E4942: bins.append(chunk)
        return js, bins, os.path.dirname(path)
    return json.load(open(path, encoding="utf-8")), [], os.path.dirname(path)


def _buffers(js, bins, base):
    out = []
    for i, b in enumerate(js.get("buffers", [])):
        uri = b.get("uri")
        if uri is None: out.append(bins[0] if bins else b"")
        elif uri.startswith("data:"): out.append(base64.b64decode(uri.split(",", 1)[1]))
        else:
            from urllib.parse import unquote
            out.append(open(os.path.join(base, unquote(uri)), "rb").read())
    return out


def _accessor(js, bufs, idx):
    a = js["accessors"][idx]; bv = js["bufferViews"][a["bufferView"]]
    dt = np.dtype(_COMP[a["componentType"]]); n = _NUM[a["type"]]
    start = bv.get("byteOffset", 0) + a.get("byteOffset", 0); stride = bv.get("byteStride", 0)
    buf = bufs[bv["buffer"]]
    if stride and stride != dt.itemsize * n:
        raw = np.frombuffer(buf, np.uint8, count=stride * (a["count"] - 1) + dt.itemsize * n, offset=start)
        idxs = (np.arange(a["count"])[:, None] * stride + np.arange(dt.itemsize * n)[None]).ravel()
        arr = raw[idxs].view(dt).reshape(a["count"], n)
    else:
        arr = np.frombuffer(buf, dt, count=a["count"] * n, offset=start).reshape(a["count"], n)
    return arr


def _node_matrix(n):
    if "matrix" in n: return np.array(n["matrix"], float).reshape(4, 4).T
    M = np.eye(4)
    if "scale" in n: M = np.diag(list(n["scale"]) + [1.0])
    if "rotation" in n:
        x, y, z, w = n["rotation"]
        R = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                      [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                      [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
        T = np.eye(4); T[:3, :3] = R; M = T @ M
    if "translation" in n:
        T = np.eye(4); T[:3, 3] = n["translation"]; M = T @ M
    return M


def _texture(js, bufs, base, prim):
    """Base-colour image of a primitive as an RGB array, or None."""
    try:
        import cv2
        mat = js["materials"][prim["material"]]; tex = mat["pbrMetallicRoughness"]["baseColorTexture"]["index"]
        img = js["images"][js["textures"][tex]["source"]]
        if "bufferView" in img:
            bv = js["bufferViews"][img["bufferView"]]; raw = bufs[bv["buffer"]][bv.get("byteOffset", 0): bv.get("byteOffset", 0) + bv["byteLength"]]
        elif img.get("uri", "").startswith("data:"): raw = base64.b64decode(img["uri"].split(",", 1)[1])
        else:
            from urllib.parse import unquote
            raw = open(os.path.join(base, unquote(img["uri"])), "rb").read()
        im = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        return None if im is None else im[:, :, ::-1]
    except Exception:
        return None


def load_mesh(path, with_colour=False):
    """Returns (vertices Nx3 in metres, triangles Mx3). glTF is Y-up.
    with_colour=True also returns a list of parts: (first_triangle, n_triangles, uv per vertex or None, texture or None, flat RGB)."""
    js, bins, base = _read_gltf(path)
    if "KHR_draco_mesh_compression" in js.get("extensionsRequired", []):
        raise ValueError("this file uses Draco compression; export it again without compression, or as PLY or OBJ")
    bufs = _buffers(js, bins, base); V, F, UV, parts, nv, nf = [], [], [], [], 0, 0

    def walk(i, M):
        nonlocal nv, nf
        n = js["nodes"][i]; M = M @ _node_matrix(n)
        if "mesh" in n:
            for p in js["meshes"][n["mesh"]]["primitives"]:
                if p.get("mode", 4) != 4 or "POSITION" not in p["attributes"]: continue
                v = _accessor(js, bufs, p["attributes"]["POSITION"]).astype(np.float64)
                v = (M[:3, :3] @ v.T).T + M[:3, 3]
                f = _accessor(js, bufs, p["indices"]).astype(np.int64).reshape(-1, 3) if "indices" in p else np.arange(len(v)).reshape(-1, 3)
                if with_colour:
                    uv = _accessor(js, bufs, p["attributes"]["TEXCOORD_0"]).astype(np.float64) if "TEXCOORD_0" in p["attributes"] else None
                    flat = (200, 200, 200)
                    try:
                        bc = js["materials"][p["material"]]["pbrMetallicRoughness"].get("baseColorFactor")
                        if bc: flat = tuple(int(255 * c) for c in bc[:3])
                    except Exception: pass
                    UV.append(uv if uv is not None else np.zeros((len(v), 2)))
                    parts.append((nf, len(f), uv is not None, _texture(js, bufs, base, p) if uv is not None else None, flat))
                V.append(v); F.append(f + nv); nv += len(v); nf += len(f)
        for c in n.get("children", []): walk(c, M)

    scenes = js.get("scenes") or [{"nodes": list(range(len(js.get("nodes", []))))}]
    for r in scenes[js.get("scene", 0)]["nodes"]: walk(r, np.eye(4))
    if not V: raise ValueError("no triangle mesh found in this file")
    if with_colour: return np.vstack(V), np.vstack(F), np.vstack(UV), parts
    return np.vstack(V), np.vstack(F)


def sample_surface(V, F, n=3_000_000, seed=0, UV=None, parts=None):
    """Points spread evenly over the triangles (so big flat walls are not left empty).
    With UV and parts, also returns an RGB colour per point taken from the scan's photo texture."""
    a, b, c = V[F[:, 0]], V[F[:, 1]], V[F[:, 2]]
    area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    rng = np.random.default_rng(seed); t = rng.choice(len(F), n, p=area / area.sum())
    u, v = rng.random(n), rng.random(n); flip = u + v > 1; u[flip], v[flip] = 1 - u[flip], 1 - v[flip]
    P = a[t] + u[:, None] * (b[t] - a[t]) + v[:, None] * (c[t] - a[t])
    if UV is None: return P, float(area.sum())
    col = np.full((n, 3), 200, np.uint8)
    ua, ub, uc = UV[F[:, 0]], UV[F[:, 1]], UV[F[:, 2]]
    puv = ua[t] + u[:, None] * (ub[t] - ua[t]) + v[:, None] * (uc[t] - ua[t])
    for f0, nf, has_uv, tex, flat in parts:
        m = (t >= f0) & (t < f0 + nf)
        if not m.any(): continue
        if tex is None: col[m] = flat; continue
        h, w = tex.shape[:2]
        px = np.clip((puv[m, 0] % 1.0) * w, 0, w - 1).astype(int); py = np.clip((puv[m, 1] % 1.0) * h, 0, h - 1).astype(int)
        col[m] = tex[py, px]
    return P, float(area.sum()), col


def build_map(path, res=2.5, up_axis=None):
    """Same map structure as the video path (see scene_planner.build_map), in cm."""
    V, F, UV, parts = load_mesh(path, with_colour=True)
    P, area, col = sample_surface(V, F, n=4_000_000, UV=UV, parts=parts); P = P * 100.0
    # which axis is up? glTF says Y, some apps export Z-up: pick the axis whose floor layer is biggest
    best = None
    for ax in ([1, 2, 0] if up_axis is None else [up_axis]):
        h = P[:, ax]; hist, edges = np.histogram(h, bins=np.arange(h.min(), h.max() + 4, 4))
        lowhalf = edges[:-1] < np.percentile(h, 35)
        if not lowhalf.any(): continue
        k = int(np.argmax(np.where(lowhalf, hist, 0)))
        if best is None or hist[k] > best[0]: best = (int(hist[k]), ax, edges[k] + 2.0)
        if up_axis is None and ax == 1 and hist[k] > 0.02 * len(h): break      # glTF is Y-up; accept it whenever Y has any floor layer
    _, ax, floor = best
    other = [i for i in range(3) if i != ax]
    xy = P[:, other]; hh = P[:, ax] - floor
    x0, y0 = xy.min(0) - 20; x1, y1 = xy.max(0) + 20
    nx, ny = int((x1 - x0) / res) + 1, int((y1 - y0) / res) + 1
    ix = ((xy[:, 0] - x0) / res).astype(int); iy = ((xy[:, 1] - y0) / res).astype(int)
    # photo-like view from above: for every small square, the colour of the highest thing below head height
    kk = 2; pr = res / kk; PX, PY = nx * kk, ny * kk
    jx = np.clip(((xy[:, 0] - x0) / pr).astype(int), 0, PX - 1); jy = np.clip(((xy[:, 1] - y0) / pr).astype(int), 0, PY - 1)
    keep = hh < 190.0
    order = np.argsort(hh[keep]); lin = (jy[keep] * PX + jx[keep])[order]
    plan = np.zeros((PY * PX, 3), np.uint8); seen = np.zeros(PY * PX, bool)
    plan[lin] = col[keep][order]; seen[lin] = True             # later (higher) points overwrite lower ones
    plan = plan.reshape(PY, PX, 3); seen = seen.reshape(PY, PX)
    import cv2
    filled = cv2.dilate(plan, np.ones((3, 3), np.uint8)); plan[~seen] = filled[~seen]
    seen2 = cv2.dilate(seen.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    plan[~seen2] = (233, 236, 240)                             # never scanned: light, like the paper of a floor plan
    # walls and tall furniture drawn as firm dark lines, the way a floor plan shows them
    wk = (hh > 110.0) & (hh < 185.0); cnt = np.bincount(jy[wk] * PX + jx[wk], minlength=PY * PX).reshape(PY, PX)
    wall = cv2.dilate((cnt >= 2).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    plan[wall] = (38, 44, 66)
    return dict(ix=ix, iy=iy, hh=hh, shape=(ny, nx), res=res, x0=float(x0), y0=float(y0), cam=None, cam_h=140.0, plan_rgb=plan, plan_k=kk,
                pts3=np.column_stack([xy, hh]).astype(np.float32), col=col,
                up_axis=ax, mesh_area_m2=area / 1.0, n_triangles=int(len(F)), height_cm=float(np.percentile(hh, 99)),
                size_m=[float((x1 - x0) / 100), float((y1 - y0) / 100)], source="scan")


def set_route(m, start_xy, goal_xy, blocked=None):
    """Start and goal in map cells (x, y). The 'walked route' becomes the shortest way
    through open floor between them, used for display and for finding the tight spot."""
    from scipy import ndimage
    s, g = np.array(start_xy, float), np.array(goal_xy, float)
    route = np.stack([np.linspace(s[0], g[0], 60), np.linspace(s[1], g[1], 60)], 1)
    if blocked is not None:
        free = ~ndimage.binary_dilation(blocked, iterations=int(round(20 / m["res"])))      # keep a person's width from walls
        si, gi = (int(s[1]), int(s[0])), (int(g[1]), int(g[0]))
        if free[si] and free[gi]:
            import heapq
            dist = np.full(free.shape, np.inf); prev = {}; dist[si] = 0; pq = [(0.0, si)]
            nb = [(-1, 0, 1), (1, 0, 1), (0, -1, 1), (0, 1, 1), (-1, -1, 1.414), (-1, 1, 1.414), (1, -1, 1.414), (1, 1, 1.414)]
            while pq:
                d, u = heapq.heappop(pq)
                if u == gi: break
                if d > dist[u]: continue
                for dy, dx, w in nb:
                    v = (u[0] + dy, u[1] + dx)
                    if 0 <= v[0] < free.shape[0] and 0 <= v[1] < free.shape[1] and free[v] and d + w < dist[v]:
                        dist[v] = d + w; prev[v] = u; heapq.heappush(pq, (d + w, v))
            if gi in prev:
                path = [gi]
                while path[-1] != si: path.append(prev[path[-1]])
                path = np.array(path[::-1], float)[:, ::-1]
                step = max(1, int(round(15 / m["res"])))
                route = path[::step] if len(path) > 2 * step else path
                if not np.allclose(route[-1], path[-1]): route = np.vstack([route, path[-1]])
    m["cam"] = route; m["endpoints"] = (s, g)
    m["radius"] = 90.0     # the item may begin and finish anywhere within 90 cm of the clicked points
    return m


def picture(m, route=None, start=None, goal=None, spot=None, max_side=1400, marks=None, title=None, info=None):
    """The plan with the route drawn the same way as in the eye-level pictures: an orange band on the
    floor as wide as the item, doorways outlined in blue with their width, the item drawn to scale at the
    tightest spot, numbered pins that match the pictures, and distance marks along the way.
    info (optional): res (cm per cell), band_cm, item=dict(x, y, hx, hy, foot, text, colour), pins=[dict(n, x, y)].
    Returns BGR image and its scale (pixels per map cell)."""
    import cv2
    info = info or {}; res = info.get("res") or m.get("res")
    img = np.ascontiguousarray(m["plan_rgb"][:, :, ::-1]); k = m["plan_k"]
    z = min(3.0, max(1.0, max_side / max(img.shape[:2])))
    img = cv2.resize(img, None, fx=z, fy=z, interpolation=cv2.INTER_CUBIC); k = k * z
    P = lambda p: (int(round(p[0] * k)), int(round(p[1] * k)))  # noqa: E731
    cm = (k / res) if res else None                      # screen pixels per centimetre
    ORANGE, BLUE, GREY, PURPLE = (20, 120, 240), (190, 110, 30), (95, 95, 95), (140, 60, 130)
    placed = []

    def tag(p, text, colour, fs=0.55, lead=True):
        """Label near point p, moved up or down until it does not cover another label."""
        x, y = P(p); (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, fs, 2)
        x0 = min(max(4, x - tw // 2), img.shape[1] - tw - 12)
        for dy in (-30, 46, -60, 76, -90, 106, -120, 136, -150, 166):
            y0 = min(max(th + 14, y + dy), img.shape[0] - 10); box = (x0 - 8, y0 - th - 10, x0 + tw + 8, y0 + 8)
            if not any(box[0] < q[2] and q[0] < box[2] and box[1] < q[3] and q[1] < box[3] for q in placed): break
        placed.append(box)
        if lead: cv2.line(img, (x, y), (x0 + tw // 2, y0 - th // 2), (255, 255, 255), 2, cv2.LINE_AA)
        cv2.rectangle(img, (x0 - 6, y0 - th - 8), (x0 + tw + 6, y0 + 6), colour, -1); cv2.rectangle(img, (x0 - 6, y0 - th - 8), (x0 + tw + 6, y0 + 6), (255, 255, 255), 1)
        cv2.putText(img, text, (x0, y0), cv2.FONT_HERSHEY_SIMPLEX, fs, (255, 255, 255), 2, cv2.LINE_AA)

    r = None
    if route is not None and len(route) > 1:
        r = np.asarray(route, float)
        if start is not None and goal is not None:        # only the stretch that is checked, from START to END
            i0 = int(np.argmin(np.linalg.norm(r - np.asarray(start, float), axis=1))); i1 = int(np.argmin(np.linalg.norm(r - np.asarray(goal, float), axis=1)))
            if i1 - i0 >= 2: r = r[i0:i1 + 1]
        pts = np.array([P(p) for p in r], np.int32)
        band = max(10, int(round((info.get("band_cm") or 45.0) * cm))) if cm else 12
        over = img.copy(); cv2.polylines(over, [pts], False, ORANGE, band, cv2.LINE_AA); cv2.addWeighted(over, 0.5, img, 0.5, 0, img)
        cv2.polylines(img, [pts], False, (255, 255, 255), 4, cv2.LINE_AA); cv2.polylines(img, [pts], False, (10, 90, 220), 2, cv2.LINE_AA)
        if res:      # arrows showing the direction of travel, and distance marks from the start
            seg = np.linalg.norm(np.diff(r, axis=0), axis=1) * res; s = np.r_[0, np.cumsum(seg)]; total = s[-1]
            at = lambda d: np.array([np.interp(d, s, r[:, 0]), np.interp(d, s, r[:, 1])])  # noqa: E731
            every = 100 if total < 1200 else 200 if total < 3000 else 500
            for d in np.arange(every / 2, total - 30, every):
                c, a, b = at(d), at(d - 10), at(d + 10); t = (b - a) / (np.linalg.norm(b - a) + 1e-9); n = np.array([-t[1], t[0]]); q = np.array(P(c), float)
                tri = np.array([q + t * 11, q - t * 7 + n * 8, q - t * 7 - n * 8], np.int32)
                cv2.fillPoly(img, [tri], (255, 255, 255), cv2.LINE_AA); cv2.polylines(img, [tri], True, (10, 90, 220), 2, cv2.LINE_AA)
            for d in np.arange(every, total - 40, every):
                c, a, b = at(d), at(d - 10), at(d + 10); t = (b - a) / (np.linalg.norm(b - a) + 1e-9); n = np.array([-t[1], t[0]])
                h = band / 2 / k
                cv2.line(img, P(c - n * h), P(c + n * h), (255, 255, 255), 2, cv2.LINE_AA)
                q = P(c + n * h); txt = f"{d / 100:.0f} m"; (tw, th), _ = cv2.getTextSize(txt, cv2.FONT_HERSHEY_SIMPLEX, 0.48, 1)
                x_, y_ = q[0] + (6 if n[0] >= 0 else -tw - 6), q[1] + th // 2
                cv2.rectangle(img, (x_ - 3, y_ - th - 3), (x_ + tw + 3, y_ + 4), (255, 255, 255), -1); cv2.putText(img, txt, (x_, y_), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (40, 40, 40), 1, cv2.LINE_AA)
                placed.append((x_ - 3, y_ - th - 3, x_ + tw + 3, y_ + 4))
    # openings and passages, drawn where they are and as wide as they are
    for mk in (marks or []):
        c = np.array([mk["x"], mk["y"]])
        if mk["kind"] == "doorway" and mk.get("dir") and res:
            d = np.array(mk["dir"]); h = mk["width"] / 2 / res; a, b = P(c - d * h), P(c + d * h)
            cv2.line(img, a, b, (255, 255, 255), 9, cv2.LINE_AA); cv2.line(img, a, b, BLUE, 5, cv2.LINE_AA)
            for q in (a, b): cv2.circle(img, q, 6, (255, 255, 255), -1, cv2.LINE_AA); cv2.circle(img, q, 4, BLUE, -1, cv2.LINE_AA)
        else:
            x, y = P(c); cv2.circle(img, (x, y), 7, (255, 255, 255), -1, cv2.LINE_AA); cv2.circle(img, (x, y), 5, {"turn": PURPLE}.get(mk["kind"], GREY), -1, cv2.LINE_AA)
    it = info.get("item")
    if it and res:       # the item itself, to scale, where it is tightest
        w, l = sorted(it["foot"]); t = np.array([it["hx"], it["hy"]], float); t /= (np.linalg.norm(t) + 1e-9); n = np.array([-t[1], t[0]]); c = np.array([it["x"], it["y"]])
        quad = np.array([P(c + (sx * l / 2 * t + sy * w / 2 * n) / res) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))], np.int32)
        over = img.copy(); cv2.fillPoly(over, [quad], it["colour"], cv2.LINE_AA); cv2.addWeighted(over, 0.45, img, 0.55, 0, img)
        cv2.polylines(img, [quad], True, (255, 255, 255), 5, cv2.LINE_AA); cv2.polylines(img, [quad], True, it["colour"], 3, cv2.LINE_AA)
    elif spot is not None:
        cv2.circle(img, P((spot["x"], spot["y"])), 26, (255, 255, 255), 8, cv2.LINE_AA); cv2.circle(img, P((spot["x"], spot["y"])), 26, (0, 200, 255), 4, cv2.LINE_AA)
    if start is not None: cv2.circle(img, P(start), 12, (255, 255, 255), -1, cv2.LINE_AA); cv2.circle(img, P(start), 9, (70, 160, 60), -1, cv2.LINE_AA)
    if goal is not None: cv2.circle(img, P(goal), 12, (255, 255, 255), -1, cv2.LINE_AA); cv2.circle(img, P(goal), 9, (45, 55, 200), -1, cv2.LINE_AA)
    if title:
        (tw, th), _ = cv2.getTextSize(title, cv2.FONT_HERSHEY_SIMPLEX, 0.8, 2)
        cv2.rectangle(img, (10, 10), (tw + 30, th + 30), (61, 33, 20), -1); cv2.putText(img, title, (20, th + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2, cv2.LINE_AA)
        placed.append((10, 10, tw + 30, th + 30))
    if cm:               # a one-metre bar, so sizes can be judged
        L = int(round(100.0 * cm)); y = img.shape[0] - 22; x = 18
        cv2.rectangle(img, (x - 8, y - 24), (x + L + 8, y + 12), (255, 255, 255), -1); cv2.line(img, (x, y), (x + L, y), (40, 40, 40), 3)
        for xx in (x, x + L): cv2.line(img, (xx, y - 6), (xx, y + 6), (40, 40, 40), 3)
        cv2.putText(img, "1 metre", (x + 4, y - 9), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (40, 40, 40), 1, cv2.LINE_AA)
        placed.append((x - 8, y - 24, x + L + 8, y + 12))
    # numbered pins: the same numbers as the pictures
    for pn in info.get("pins", []):
        x, y = P((pn["x"], pn["y"])); txt = str(pn["n"]); (tw, th), _ = cv2.getTextSize(txt, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
        x, y = x - 26, y                                   # beside the route, not on it
        cv2.circle(img, (x, y), 15, (255, 255, 255), -1, cv2.LINE_AA); cv2.circle(img, (x, y), 13, (61, 33, 20), -1, cv2.LINE_AA)
        cv2.putText(img, txt, (x - tw // 2, y + th // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2, cv2.LINE_AA)
        placed.append((x - 16, y - 16, x + 16, y + 16))
    if start is not None: tag(start, "START", (60, 140, 50))
    if goal is not None: tag(goal, "END", (40, 50, 190))
    if it and res: tag((it["x"], it["y"]), it["text"], it["colour"], 0.6)
    elif spot is not None: tag((spot["x"], spot["y"]), "TIGHTEST SPOT", (0, 150, 210))
    for mk in (marks or []):
        tag((mk["x"], mk["y"]), mk["text"].replace("  about", ":").replace(" wide", "") + (" wide" if mk["kind"] != "turn" else ""), {"doorway": BLUE, "turn": PURPLE}.get(mk["kind"], GREY))
    if info.get("legend", r is not None):
        rows = [(ORANGE, "Orange band: the path" + (", as wide as your item" if info.get("band_cm") else "")), (BLUE, "Blue bar: a doorway, drawn at its real width"),
                ((61, 33, 20), "Numbers: the same places as the pictures"), ((40, 40, 40), "Small marks: distance walked from the start")]
        if not info.get("pins"): rows.pop(2)
        bar = np.full((26 * len(rows) + 14, img.shape[1], 3), 255, np.uint8)
        for i_, (c_, t_) in enumerate(rows):
            cv2.rectangle(bar, (14, 12 + 26 * i_), (34, 26 + 26 * i_), c_, -1); cv2.putText(bar, t_, (44, 25 + 26 * i_), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (40, 40, 40), 1, cv2.LINE_AA)
        img = np.vstack([img, bar])
    return img, k


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scan"); ap.add_argument("--png")
    a = ap.parse_args()
    m = build_map(a.scan)
    print(f"{m['n_triangles']:,} triangles, {m['mesh_area_m2'] / 1e0:.1f} m2 of surface, {m['size_m'][0]:.1f} x {m['size_m'][1]:.1f} m, up axis {'XYZ'[m['up_axis']]}, top at {m['height_cm']:.0f} cm above the floor")
    if a.png:
        import cv2
        from .scene_planner import blocked_for_height
        b = blocked_for_height(m, 150.0)
        cv2.imwrite(a.png, np.where(b, 40, 235).astype(np.uint8))


if __name__ == "__main__":
    main()
