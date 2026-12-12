"""Can the item be moved along the walked route? Free-space map + motion planner.

No doors or turns are detected. The 3D scene is flattened into a plan-view map:
  free     = floor that the camera actually saw, with nothing standing on it up to the
             item's height (so a door head blocks an item carried taller than the door);
  blocked  = walls, furniture, door frames, and anything never seen.
The planner then asks whether the item's footprint can travel, turning as needed, from
where the walk started to where it ended. Growing or shrinking the obstacles until the
answer flips gives the room to spare (cm).

    python -m willitfit.recon.scene_planner <scene_dir> --item L D H [--scale 1.0] [--png map.png]
"""
from __future__ import annotations
import argparse, math
from pathlib import Path
import numpy as np
from scipy import ndimage, signal
from .clearance_profile import load, smooth
from ..planner2d import _raster, rotate, flood


def snap_walls(xy, hh, band=(30.0, 200.0), tol=4.0, max_lines=30, min_len=60.0, seed=0):
    """Fit straight walls and flatten the points onto them.

    Seen from above, a wall is a straight line. Reconstruction noise smears each wall into
    a band a few centimetres thick, and the inner edge of that band eats into the free
    space. We find the dominant lines among points at wall height (RANSAC, one line at a
    time), keep those backed by a tall, long run of points, and move every point within
    `tol` cm of a line onto it. Furniture and anything not on a line is left as it is.
    Returns (xy_snapped, list of (point_on_line, direction, length_cm))."""
    rng = np.random.default_rng(seed)
    cand = np.where((hh > band[0]) & (hh < band[1]))[0]
    if len(cand) < 5000: return xy, []
    sub = cand[rng.choice(len(cand), min(len(cand), 150_000), replace=False)]
    P = xy[sub].astype(np.float64); H = hh[sub]; alive = np.ones(len(P), bool)
    out = xy.copy(); walls = []; need = max(400, int(0.004 * len(P)))
    for _ in range(max_lines):
        idx = np.where(alive)[0]
        if len(idx) < need: break
        best = (0, None, None)
        for _ in range(250):
            i, j = idx[rng.integers(len(idx), size=2)]
            d = P[j] - P[i]; L = np.linalg.norm(d)
            if L < 30: continue
            d /= L; n = np.array([-d[1], d[0]])
            k = int((np.abs((P[idx] - P[i]) @ n) < tol).sum())
            if k > best[0]: best = (k, P[i].copy(), d.copy())
        k, p0, d = best
        if k < need: break
        n = np.array([-d[1], d[0]])
        inl = idx[np.abs((P[idx] - p0) @ n) < tol]
        # refine the line through its inliers (total least squares)
        c = P[inl].mean(0); _, _, vt = np.linalg.svd(P[inl] - c, full_matrices=False); d = vt[0]; n = np.array([-d[1], d[0]]); p0 = c
        inl = idx[np.abs((P[idx] - p0) @ n) < tol]
        t = (P[inl] - p0) @ d
        alive[inl] = False
        length = np.percentile(t, 98) - np.percentile(t, 2)
        if length < min_len or np.ptp(H[inl]) < 80: continue      # too short, or not a tall surface: not a wall
        walls.append((p0, d, float(length)))
        # snap every point (all heights) lying within tol of this line and within its extent
        off = (xy - p0) @ n; along = (xy - p0) @ d
        m = (np.abs(off) < tol) & (along > np.percentile(t, 1) - 5) & (along < np.percentile(t, 99) + 5)
        out[m] = (xy[m] - np.outer(off[m], n)).astype(out.dtype)
    return out, walls


SWEEP_BAND = (20.0, 120.0)   # cm above the floor: a depth ray passing here shows the space is empty at carrying height
PHONE_REACH = 160.0          # cm of map kept either side of the walk for phone captures
SWEEP_MIN = 3                # rays through a cell before it counts as seen empty


def _swept(scene_dir, a, b, up, floor, x0, y0, nx, ny, res, scale, views=None, every=5, step=5.0, stop_short=15.0):
    """Cells the phone's depth sensor looked straight through. Each depth reading is a line from the phone to a
    surface, and everything along that line is empty. So the person does not have to film the floor: looking ahead
    is enough to know the way is clear, and anything standing in the way still shows up as points. None for videos."""
    f = Path(scene_dir) / "scene.npz"
    if not (Path(scene_dir) / "capture.json").exists() or not f.exists(): return None
    from .clearance_profile import scene_arrays
    z = scene_arrays(scene_dir)
    if "see" not in z: return None
    P = z["pts3d"]; S = z["see"]; C = z["poses"][:, :3, 3]; cnt = np.zeros((ny, nx), np.int32)
    ts = np.arange(30.0, 450.0, step, dtype=np.float32)
    for i in (range(len(P)) if views is None else views):
        p = P[i][::every, ::every][S[i][::every, ::every]].astype(np.float32) * scale
        if len(p) == 0: continue
        c = C[i].astype(np.float32) * scale; v = p - c; L = np.linalg.norm(v, axis=1); v /= L[:, None]
        q = c + v[:, None, :] * ts[None, :, None]; keep = ts[None, :] < (L[:, None] - stop_short)
        hh = q @ up - floor; keep &= (hh > SWEEP_BAND[0]) & (hh < SWEEP_BAND[1]); q = q[keep]
        jx = ((q @ a - x0) / res).astype(int); jy = ((q @ b - y0) / res).astype(int); ok = (jx >= 0) & (jx < nx) & (jy >= 0) & (jy < ny)
        hit = np.zeros((ny, nx), bool); hit[jy[ok], jx[ok]] = True; cnt += hit          # one vote per frame, so a single noisy frame cannot open a wall
    return cnt >= SWEEP_MIN


def build_map(scene_dir, res=2.5, reach=250.0, scale=1.0, views=None, fit_walls=False):
    pts, cams, up, names = load(scene_dir, stride=1, max_pts=4_000_000, views=views)
    if (Path(scene_dir) / "capture.json").exists(): reach = min(reach, PHONE_REACH)      # phone depth is only used close by, so a wide border is empty map that slows every step
    pts = pts * scale; cams = cams * scale
    a = np.cross(up, [1.0, 0, 0])
    if np.linalg.norm(a) < 0.3: a = np.cross(up, [0, 1.0, 0])
    a /= np.linalg.norm(a); b = np.cross(up, a)
    xy = np.stack([pts @ a, pts @ b], 1); h = pts @ up
    cxy = smooth(np.stack([cams @ a, cams @ b], 1), 5); ch = cams @ up
    # floor: the dense low layer under the route
    d2 = ((xy[::20, None, :] - cxy[None, ::3, :]) ** 2).sum(-1).min(1)
    low = h[::20][(d2 < 150 ** 2) & (h[::20] < np.median(ch) - 60)]
    if len(low) < 50:
        raise ValueError("the floor is not visible along this part of the walk")
    hist, edges = np.histogram(low, bins=np.arange(low.min(), low.max() + 3, 3))
    floor = edges[np.argmax(hist)] + 1.5
    walls = []
    if fit_walls:
        xy, walls = snap_walls(xy, h - floor)
    x0, y0 = cxy.min(0) - reach; x1, y1 = cxy.max(0) + reach
    nx, ny = int((x1 - x0) / res) + 1, int((y1 - y0) / res) + 1
    ix = ((xy[:, 0] - x0) / res).astype(int); iy = ((xy[:, 1] - y0) / res).astype(int)
    ok = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny)
    swept = _swept(scene_dir, a, b, up, floor, x0, y0, nx, ny, res, scale, views)
    return dict(ix=ix[ok], iy=iy[ok], hh=h[ok] - floor, shape=(ny, nx), res=res, x0=x0, y0=y0, n_walls=len(walls),
                basis=(a, b, up, float(floor)), scale=float(scale), swept=swept,
                cam=np.stack([(cxy[:, 0] - x0) / res, (cxy[:, 1] - y0) / res], 1), cam_h=float(np.median(ch) - floor))


def blocked_for_height(m, item_h, floor_tol=9.0, min_obst=12, low=14.0):
    ny, nx = m["shape"]; res = m["res"]
    fl = np.zeros((ny, nx), np.int32); ob = np.zeros((ny, nx), np.int32)
    f = np.abs(m["hh"]) < floor_tol
    np.add.at(fl, (m["iy"][f], m["ix"][f]), 1)
    split = 120.0   # below: walls and furniture (dense); above: door heads and beams (thin, so a lower count)
    o = (m["hh"] > low) & (m["hh"] < min(item_h, split))
    np.add.at(ob, (m["iy"][o], m["ix"][o]), 1)
    floor_seen = ndimage.binary_closing(fl > 0, iterations=int(round(10 / res)))
    obst = ob >= min_obst
    if item_h > split:
        oh = np.zeros((ny, nx), np.int32)
        o2 = (m["hh"] >= split) & (m["hh"] < item_h)
        np.add.at(oh, (m["iy"][o2], m["ix"][o2]), 1)
        obst |= (ob + oh >= min_obst) | (oh >= max(4, min_obst // 3))
    if m.get("source") != "scan":       # a scan's walls are clean one-cell lines; only video maps have floaters to drop
        obst = ndimage.binary_opening(obst, structure=np.ones((2, 2)))
    if m.get("swept") is not None: floor_seen = floor_seen | ndimage.binary_closing(m["swept"], iterations=2)
    free = floor_seen & ~obst
    # the walker's own body passed along the route: a 30 cm wide strip is certainly open floor
    strip = np.zeros((ny, nx), bool)
    c = m["cam"] if m.get("source") != "scan" and m.get("cam") is not None else np.zeros((0, 2))
    for p, q in zip(c[:-1], c[1:]):
        for t in np.linspace(0, 1, int(np.linalg.norm(q - p)) + 2):
            x, y = p + t * (q - p); strip[int(y), int(x)] = True
    strip = ndimage.binary_dilation(strip, iterations=int(round(15 / res)))
    free |= strip & ~obst
    # around the two ends of the route the floor behind the walker was never filmed. Unfilmed is not the same
    # as blocked: within arm's reach of each end, only things actually seen standing there count as obstacles.
    if m.get("source") != "scan" and m.get("cam") is not None and len(c) > 1:
        try:
            st, go = endpoints(m); yy, xx = np.mgrid[:ny, :nx]; r2 = (END_REACH / res) ** 2
            near_end = ((xx - st[0]) ** 2 + (yy - st[1]) ** 2 <= r2) | ((xx - go[0]) ** 2 + (yy - go[1]) ** 2 <= r2)
            free |= near_end & ~obst
        except Exception:
            pass
    return ~free


END_REACH = 130.0        # cm around the start and the end where unfilmed floor is taken as open
CARRIER = (45.0, 25.0)   # a person at each end of the item: shoulder width and body depth, cm


def reachable(blocked, footprint, start, goal, res, n_theta=48, grow=0.0, radius=40.0, want_reach=False, carriers=False, grow_item=False):
    """footprint: (w, l) in cm. grow > 0 thickens obstacles, < 0 thins them.
    With want_reach=True returns the plan-view cells the item's centre can get to."""
    pad = 0.0
    if grow_item: pad = grow                 # scans: walls are thin lines, so grow or shrink the item instead of the walls
    elif grow > 0:
        blocked = ndimage.distance_transform_edt(~blocked) * res <= grow
    elif grow < 0:
        blocked = ndimage.distance_transform_edt(blocked) * res > -grow
    w, l = sorted(footprint)
    w, l = max(2.0, w + 2 * pad), max(2.0, l + 2 * pad)          # l is the longer side on the floor; the carriers stand at its two ends
    polys = [np.array([[-l / 2, -w / 2], [l / 2, -w / 2], [l / 2, w / 2], [-l / 2, w / 2]])]
    ext_w, ext_l = w, l
    if carriers:   # two people, one at each end along the direction of travel
        cw, cd = CARRIER
        for sgn in (1, -1):
            polys.append(np.array([[sgn * l / 2, -cw / 2], [sgn * (l / 2 + cd), -cw / 2], [sgn * (l / 2 + cd), cw / 2], [sgn * l / 2, cw / 2]]))
        ext_w, ext_l = max(w, cw), l + 2 * cd
    k = int(math.ceil((math.hypot(ext_w, ext_l) / 2 + res) / res)); kx = np.arange(-k, k + 1) * res
    obs = blocked.astype(np.float32)
    vol = np.zeros((n_theta,) + blocked.shape, bool)
    for i in range(n_theta):
        th = i * math.pi / n_theta
        K = _raster([rotate(q, th) for q in polys], kx, kx).astype(np.float32)
        vol[i] = signal.correlate(obs, K, mode="same", method="fft") < 0.5
    yy, xx = np.mgrid[:blocked.shape[0], :blocked.shape[1]]
    disk = lambda c: (xx - c[0]) ** 2 + (yy - c[1]) ** 2 <= (radius / res) ** 2  # noqa: E731
    seeds = vol & disk(start)[None]
    if not seeds.any(): return np.zeros(blocked.shape, bool) if want_reach else False
    reach = flood(vol, seeds)
    if want_reach: return reach.any(0)
    return bool((reach & disk(goal)[None]).any())


def tight_spot(m, footprint, up_dim, grow, n_theta=48, near=30.0):
    """Where on the walked route the item stops once obstacles are grown by `grow` cm.
    Returns dict(view, x, y) in map cells, or None if it reaches the goal."""
    blocked = blocked_for_height(m, up_dim + 3.0)
    start, goal = endpoints(m)
    reach = reachable(blocked, footprint, start, goal, m["res"], n_theta, grow=grow, want_reach=True, carriers=m.get("carriers", False), grow_item=m.get("source") == "scan", radius=m.get("radius", 40.0))
    if not reach.any():
        c = m["cam"]; i0 = int(np.argmin(np.linalg.norm(c - start, axis=1)))
        return dict(view=i0, x=float(start[0]), y=float(start[1]), at_m=1.0, at_start=True)
    near_reach = ndimage.binary_dilation(reach, iterations=int(round(near / m["res"])))
    c = m["cam"]; d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))] * m["res"]
    i0 = int(np.argmin(np.linalg.norm(c - start, axis=1))); i1 = int(np.argmin(np.linalg.norm(c - goal, axis=1)))
    for i in range(i0, i1 + 1):
        x, y = int(round(c[i][0])), int(round(c[i][1]))
        if not near_reach[y, x]:
            return dict(view=i, x=float(c[i][0]), y=float(c[i][1]), at_m=float(d[i] / 100))
    return None


def side_margin(m, foot, up_dim, lo=-12.0, hi=24.0, tol=1.0, n_theta=48):
    start, goal = endpoints(m); blocked = blocked_for_height(m, up_dim)
    ok = lambda g: reachable(blocked, foot, start, goal, m["res"], n_theta, grow=g, carriers=m.get("carriers", False), grow_item=m.get("source") == "scan", radius=m.get("radius", 40.0))  # noqa: E731
    if not ok(lo): return lo
    if ok(hi): return hi
    a, b = lo, hi
    while b - a > tol:
        mid = (a + b) / 2
        a, b = (mid, b) if ok(mid) else (a, mid)
    return a


def head_margin(m, foot, up_dim, lo=-20.0, hi=30.0, tol=1.5, n_theta=36):
    """How much taller the item could be and still pass under every door head and beam."""
    start, goal = endpoints(m)
    ok = lambda dv: reachable(blocked_for_height(m, up_dim + dv), foot, start, goal, m["res"], n_theta, carriers=m.get("carriers", False), grow_item=m.get("source") == "scan", radius=m.get("radius", 40.0))  # noqa: E731
    if not ok(lo): return lo
    if ok(hi): return hi
    a, b = lo, hi
    while b - a > tol:
        mid = (a + b) / 2
        a, b = (mid, b) if ok(mid) else (a, mid)
    return a


def carry_options(dims, tilts=(30.0, 45.0, 60.0)):
    """Ways of carrying a box, each as ((across, along), height) of the space it sweeps.
    Three upright ways, then the longest side tilted up at an angle with either of the
    other two sides across. A tilted box is treated as filling its whole bounding box,
    which is slightly pessimistic. The carry stays the same for the whole route."""
    L, D, H = dims
    out = [((D, L), H), ((H, L), D), ((D, H), L)]
    A, (B1, B2) = max(dims), sorted(dims)[:2]
    for across, thick in ((B2, B1), (B1, B2)):
        for t in tilts:
            r = math.radians(t)
            out.append(((across, round(A * math.cos(r) + thick * math.sin(r), 1)), round(A * math.sin(r) + thick * math.cos(r), 1)))
    return out


def describe_carry(dims, foot, up_dim):
    for k, (f, u) in enumerate(carry_options(dims)):
        if tuple(f) == tuple(foot) and u == up_dim:
            if k < 3: return ["flat, as it normally stands", "on its side", "stood on end"][k] if dims[0] >= dims[2] else "upright"
            return f"long side tilted up about {(30, 45, 60)[(k - 3) % 3]} degrees"
    return "upright"


def room_to_spare(m, dims, lo=-12.0, hi=24.0, tol=1.0, n_theta=48):
    """Best over the three ways of standing the box. Returns (margin_cm, (footprint, height))."""
    best = (-1e9, None)
    start, goal = endpoints(m)
    for foot, up_dim in carry_options(dims):
        if best[0] >= hi: break
        blocked = blocked_for_height(m, up_dim)
        ok = lambda g: reachable(blocked, foot, start, goal, m["res"], n_theta, grow=g, carriers=m.get("carriers", False), grow_item=m.get("source") == "scan", radius=m.get("radius", 40.0))  # noqa: E731
        if not ok(lo): mg = lo
        elif ok(hi): mg = hi
        else:
            a, b = lo, hi
            while b - a > tol:
                mid = (a + b) / 2
                a, b = (mid, b) if ok(mid) else (a, mid)
            mg = a
        if mg > best[0]: best = (mg, (foot, up_dim))
    return best


def _simplify(P, tol):
    """A path with the detail smaller than `tol` removed (Ramer-Douglas-Peucker)."""
    P = np.asarray(P, float)
    if len(P) < 3: return P
    a, b = P[0], P[-1]; ab = b - a; L = np.linalg.norm(ab)
    d = np.linalg.norm(P - a, axis=1) if L < 1e-9 else np.abs(ab[0] * (P[:, 1] - a[1]) - ab[1] * (P[:, 0] - a[0])) / L
    i = int(np.argmax(d))
    if d[i] <= tol: return np.array([a, b])
    return np.vstack([_simplify(P[:i + 1], tol)[:-1], _simplify(P[i:], tol)])


def capture_warnings(m):
    """Plain-language problems with how the video was filmed (empty list = fine)."""
    out = []; res = m["res"]; c = m["cam"]
    step = np.linalg.norm(np.diff(c, axis=0), axis=1) * res; d = np.r_[0, np.cumsum(step)]
    if d[-1] < 250: out.append(f"The walk is only {d[-1] / 100:.1f} m long. Start two metres before the first door and end two metres inside the room.")
    # going back over the same ground: the camera LEFT a place (went more than 1.5 m away) and later came back to
    # within half a metre of it. Standing still or swaying on the spot (waiting for a door to open) is not that.
    back = 0
    for i in range(len(c)):
        dist = np.linalg.norm(c[:i] - c[i], axis=1) * res if i else np.zeros(0)
        near = np.where(dist < 50)[0]
        if len(near) and (dist[near[0]:] > 150).any(): back += 1
    # total turning, measured on the shape of the walk: the route with every wiggle smaller than half a metre
    # straightened out, so shuffling about while a door is opened does not count as turning
    simp = _simplify(c * res, 50.0); turning = 0.0
    if len(simp) >= 3:
        v = np.diff(simp, axis=0); ang = np.unwrap(np.arctan2(v[:, 1], v[:, 0])); turning = float(np.degrees(np.abs(np.diff(ang)).sum()))
    if back / len(c) > 0.08 or turning > 450: out.append("The walk goes back over the same ground. Film one steady pass in one direction, or walls can appear twice.")
    if step.max() > 150: out.append("The camera jumps more than 1.5 m between frames in places. Walk more slowly.")
    # was the floor in view along the route?
    ny, nx = m["shape"]; fl = np.zeros((ny, nx), bool)
    f = np.abs(m["hh"]) < 9; fl[m["iy"][f], m["ix"][f]] = True
    fl = ndimage.binary_dilation(fl, iterations=int(round(20 / res)))
    if m.get("swept") is not None: fl |= m["swept"]
    seen = np.mean([fl[int(round(y)), int(round(x))] for x, y in c])
    if seen < 0.7: out.append("The floor is out of view for much of the walk. Tilt the phone slightly down.")
    if not 80 <= m["cam_h"] <= 190: out.append(f"The phone height comes out at {m['cam_h']:.0f} cm, so the size of the scene may be wrong.")
    return out


def _free_width(blocked, p, n, res, max_cm=400.0):
    """Open distance through point p (cells) along direction n, in cm."""
    w = 0
    for sgn in (1, -1):
        k = 0
        while k * res < max_cm:
            q = p + sgn * n * (k + 1); x, y = int(round(q[0])), int(round(q[1]))
            if not (0 <= x < blocked.shape[1] and 0 <= y < blocked.shape[0]) or blocked[y, x]: break
            k += 1
        w += k
    return w * res


def _hit(blocked, q):
    x, y = int(round(q[0])), int(round(q[1]))
    return not (0 <= x < blocked.shape[1] and 0 <= y < blocked.shape[0]) or bool(blocked[y, x])


def landmarks(m, route=None):
    """Things an ordinary person can recognise: doorways (something overhead at door height
    across open floor), and along the route the turns and the corridors.
    Returns a list of dicts: kind, x, y (cells), text, and at_m for those on the route."""
    ny, nx = m["shape"]; res = m["res"]; out = []
    blocked = blocked_for_height(m, 100.0)
    oh = np.full((ny, nx), np.inf); sel = m["hh"] > 150
    np.minimum.at(oh, (m["iy"][sel], m["ix"][sel]), m["hh"][sel])
    head = (oh >= 185) & (oh <= 220)
    head = ndimage.binary_dilation(head, iterations=1) & ~blocked
    lab, n = ndimage.label(head, structure=np.ones((3, 3)))
    doors = []
    for i in range(1, n + 1):
        ys, xs = np.where(lab == i)
        if len(xs) < 8: continue
        P = np.stack([xs, ys], 1).astype(float); c = P.mean(0)
        _, sv, vt = np.linalg.svd(P - c, full_matrices=False); d = vt[0]
        t = (P - c) @ d; length = (t.max() - t.min()) * res; thick = (np.abs((P - c) @ vt[1]).max() * 2 + 1) * res
        if not (45 <= length <= 160) or thick > 45: continue
        cx, cy = int(round(c[0])), int(round(c[1]))
        if blocked[cy, cx]: continue
        w = _free_width(blocked, c, d, res)
        if not 50 <= w <= 150: continue
        doors.append(dict(kind="doorway", x=float(c[0]), y=float(c[1]), width=float(w), dir=[float(d[0]), float(d[1])], text=f"DOORWAY  about {w:.0f} cm"))
    if route is not None and len(route) > 3:
        r = np.asarray(route, float); seg = np.linalg.norm(np.diff(r, axis=0), axis=1) * res; s = np.r_[0, np.cumsum(seg)]
        for d_ in doors:                       # where along the route is each doorway (if the route passes it)
            dv = r - [d_["x"], d_["y"]]; ax = np.array(d_["dir"]); along = dv @ ax; across = np.abs(dv[:, 0] * ax[1] - dv[:, 1] * ax[0])
            inside = np.abs(along) * res <= d_["width"] / 2 + 12            # between the two jambs (with a little slack)
            if inside.any():
                j = int(np.where(inside)[0][np.argmin(across[inside])])
                if across[j] * res < 45: d_["at_m"] = float(s[j] / 100)     # and passing through the door plane
        # turns: heading change of more than 50 degrees within about 1.5 m of route
        def heading(a, b):
            if a < 0 or b > s[-1]: return None
            i0, i1 = min(int(np.searchsorted(s, a)), len(r) - 1), min(int(np.searchsorted(s, b)), len(r) - 1)
            v = r[i1] - r[i0]; n_ = np.linalg.norm(v)
            return None if n_ * res < 25 else v / n_
        last = -1e9
        for i in range(len(r)):
            if s[i] - last < 180: continue
            hin, hout = heading(s[i] - 110, s[i] - 15), heading(s[i] + 15, s[i] + 110)
            if hin is None or hout is None: continue
            ang = np.degrees(np.arccos(np.clip(hin @ hout, -1, 1)))
            if ang >= 50:
                side = "left" if ((hin[0] * hout[1] - hin[1] * hout[0]) < 0) != (m.get("swept") is not None) else "right"          # phone walks are mapped mirrored to videos (checked against the photos, 12 Dec)
                out.append(dict(kind="turn", x=float(r[i][0]), y=float(r[i][1]), at_m=float(s[i] / 100), text=f"TURN {side.upper()}")); last = s[i]
        # corridors: stretches of at least 2 m where the open width across the route stays under 160 cm
        widths = []
        for i in range(len(r)):
            j0, j1 = max(0, i - 2), min(len(r) - 1, i + 2); t = r[j1] - r[j0]; n_ = np.linalg.norm(t)
            widths.append(_free_width(blocked, r[i], np.array([-t[1], t[0]]) / n_, res) if n_ > 0 else np.inf)
        widths = np.array(widths)
        # doorways found from the walls, not the head: a short place where the open width drops well below
        # the width a metre or two before and after it. This catches frames and openings with no standard head.
        fin = np.where(np.isfinite(widths), widths, 400.0)
        for i in range(len(r)):
            if not (50 <= fin[i] <= 125): continue
            a0 = (s >= s[i] - 220) & (s <= s[i] - 70); b0 = (s >= s[i] + 70) & (s <= s[i] + 220); near = np.abs(s - s[i]) <= 45
            if a0.sum() < 2 or b0.sum() < 2: continue
            if fin[i] > fin[near].min() + 1e-6: continue                                   # only the narrowest point of the pinch
            if min(np.median(fin[a0]), np.median(fin[b0])) < fin[i] + 25: continue           # must open up by 25 cm on both sides
            if any(abs(q.get("at_m", -99) * 100 - s[i]) < 110 for q in doors): continue     # the head-based finder already has it
            j0, j1 = max(0, i - 2), min(len(r) - 1, i + 2); t = r[j1] - r[j0]; n_ = np.linalg.norm(t)
            if n_ == 0: continue
            nrm = np.array([-t[1], t[0]]) / n_
            # centre the mark between the two walls
            k1 = k2 = 0
            while k1 * res < 400 and not _hit(blocked, r[i] + nrm * (k1 + 1)): k1 += 1
            while k2 * res < 400 and not _hit(blocked, r[i] - nrm * (k2 + 1)): k2 += 1
            cpt = r[i] + nrm * (k1 - k2) / 2.0
            doors.append(dict(kind="doorway", x=float(cpt[0]), y=float(cpt[1]), width=float(fin[i]), dir=[float(nrm[0]), float(nrm[1])], at_m=float(s[i] / 100),
                              by="walls", text=f"NARROW POINT  about {fin[i]:.0f} cm"))
        narrow = widths < 160; i = 0
        while i < len(r):
            if narrow[i]:
                j = i
                while j + 1 < len(r) and narrow[j + 1]: j += 1
                if s[j] - s[i] >= 200:
                    k = (i + j) // 2
                    out.append(dict(kind="corridor", x=float(r[k][0]), y=float(r[k][1]), at_m=float(s[k] / 100), length_m=float((s[j] - s[i]) / 100),
                                    width=float(np.median(widths[i:j + 1])), i0=int(i), i1=int(j), text=f"CORRIDOR  about {np.median(widths[i:j + 1]):.0f} cm wide"))
                i = j + 1
            else: i += 1
    return doors + out


def _cast(blocked, p, n, res, max_cm=400.0):
    """Cells walked from p along n until something blocks the way."""
    k = 0
    while k * res < max_cm and not _hit(blocked, p + n * (k + 1)): k += 1
    return k


def refine_doorways(m, marks, turn_deg=40, reach_cm=45.0):
    """Measure each doorway squarely. A walker rarely crosses a doorway at a right angle, and a width taken
    across the walking direction is then too wide and the opening is drawn askew. Here the measuring line is
    turned and slid along the walk until the gap is narrowest: that is the opening, its jambs and its facing."""
    blocked = blocked_for_height(m, 100.0); res = m["res"]; r = np.asarray(m["cam"], float)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(r, axis=0), axis=1))] * res
    for q in marks:
        if q.get("kind") != "doorway" or q.get("at_m") is None: continue
        best = None
        for i in np.where(np.abs(s - q["at_m"] * 100.0) <= reach_cm)[0]:
            j0, j1 = max(0, i - 3), min(len(r) - 1, i + 3); t = r[j1] - r[j0]; n_ = np.linalg.norm(t)
            if n_ < 1e-6 or _hit(blocked, r[i]): continue
            base = np.array([-t[1], t[0]]) / n_
            for deg in range(-turn_deg, turn_deg + 1, 5):
                a_ = np.radians(deg); n = np.array([base[0] * np.cos(a_) - base[1] * np.sin(a_), base[0] * np.sin(a_) + base[1] * np.cos(a_)])
                k1, k2 = _cast(blocked, r[i], n, res), _cast(blocked, r[i], -n, res); w = (k1 + k2 + 1) * res
                if k1 * res >= 400 or k2 * res >= 400: continue          # open on one side: not an opening
                if best is None or w < best[0]: best = (w, r[i] + n * (k1 - k2) / 2.0, n, float(s[i]))
        if best is None or not (45.0 <= best[0] <= q["width"] + 2.5): continue
        w, c, n, at = best
        q.update(askew_width=float(q["width"]), width=float(w), x=float(c[0]), y=float(c[1]), dir=[float(n[0]), float(n[1])], at_m=at / 100.0, squared=True)
        if "text" in q: q["text"] = q["text"].rsplit("about", 1)[0] + f"about {w:.0f} cm"
    return marks


def display_path(m, clear_cm=25.0, hop_cm=300.0):
    """The walk as it is SHOWN: the same way through, without the walker's sway. Long wobbles are pulled straight
    wherever a straight line keeps at least the room the walker had, then the corners are rounded.
    Measurements never use this line; they use the real walk."""
    if m.get("path") is not None: return m["path"]
    r = np.asarray(m["cam"], float); res = m["res"]
    if len(r) < 4: m["path"] = r; return r
    blocked = blocked_for_height(m, 100.0); dt = ndimage.distance_transform_edt(~blocked) * res; ny, nx = blocked.shape
    def room(pp):
        x = np.clip(np.round(pp[:, 0]).astype(int), 0, nx - 1); y = np.clip(np.round(pp[:, 1]).astype(int), 0, ny - 1); return dt[y, x]
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(r, axis=0), axis=1))] * res; own = room(r)
    keep = [0]; i = 0
    while i < len(r) - 1:
        j = i + 1
        for k in range(len(r) - 1, i + 1, -1):
            if s[k] - s[i] > hop_cm: continue
            n = max(2, int(np.linalg.norm(r[k] - r[i]) * res / 5.0)); seg = r[i] + (r[k] - r[i]) * np.linspace(0, 1, n)[:, None]
            if room(seg).min() >= min(clear_cm, own[i:k + 1].min()) - 1e-6: j = k; break
        keep.append(j); i = j
    q = r[keep]; sq = np.r_[0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))] * res
    t = np.arange(0, sq[-1] + 1e-6, 10.0); P = np.stack([np.interp(t, sq, q[:, 0]), np.interp(t, sq, q[:, 1])], 1)
    for _ in range(2):          # round the corners: a 50 cm running mean, ends held
        k = 5; pad = np.r_[np.repeat(P[:1], k // 2, 0), P, np.repeat(P[-1:], k // 2, 0)]
        P = np.stack([np.convolve(pad[:, 0], np.ones(k) / k, "valid"), np.convolve(pad[:, 1], np.ones(k) / k, "valid")], 1)
    m["path"] = P; return P


PHONE_END_INSET = 30.0       # cm: a phone walk is trusted right up to where the person stopped


def endpoints(m, inset=100.0):
    """Start and goal: the points one metre in from each end of the walked route
    (the floor behind the walker at the very start and end is never seen). A walk filmed in the phone app
    ends where the person stopped, so the item is taken all the way in."""
    if m.get("endpoints") is not None: return m["endpoints"]
    if m.get("swept") is not None: inset = PHONE_END_INSET
    c = m["cam"]; d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))] * m["res"]
    i0 = int(np.searchsorted(d, min(inset, d[-1] * 0.2))); i1 = int(np.searchsorted(d, max(d[-1] - inset, d[-1] * 0.8)))
    return c[i0], c[min(i1, len(c) - 1)]


def save_png(m, blocked, path, spot=None):
    import cv2
    img = np.where(blocked, 40, 235).astype(np.uint8); img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    c = m["cam"].astype(int)
    for p, q in zip(c[:-1], c[1:]): cv2.line(img, tuple(p), tuple(q), (30, 120, 240), 2)
    st, go = endpoints(m)
    cv2.circle(img, tuple(st.astype(int)), 6, (60, 170, 60), -1); cv2.circle(img, tuple(go.astype(int)), 6, (40, 40, 200), -1)
    if spot: cv2.circle(img, (int(spot["x"]), int(spot["y"])), 14, (0, 200, 255), 3)
    ys, xs = np.where(~blocked); pad = 20
    img = img[max(0, ys.min() - pad):ys.max() + pad, max(0, xs.min() - pad):xs.max() + pad]
    cv2.imwrite(path, cv2.resize(img, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene_dir"); ap.add_argument("--item", nargs=3, type=float, required=True, metavar=("L", "D", "H"))
    ap.add_argument("--scale", type=float, default=1.0); ap.add_argument("--sigma", type=float, default=3.0)
    ap.add_argument("--png")
    a = ap.parse_args()
    from scipy.stats import norm
    m = build_map(a.scene_dir, scale=a.scale)
    mg, how = room_to_spare(m, a.item)
    p = float(norm.cdf(mg / a.sigma))
    verdict = "FITS" if p >= 0.9 else "WILL NOT FIT" if p <= 0.1 else "TOO CLOSE TO CALL"
    foot, upd = how
    print(f"{a.item[0]:.0f} x {a.item[1]:.0f} x {a.item[2]:.0f} cm -> {verdict} (confidence {p:.0%}, room to spare {mg:+.1f} cm; best carried {upd:.0f} cm tall, footprint {foot[0]:.0f} x {foot[1]:.0f})")
    if a.png: save_png(m, blocked_for_height(m, upd + 3.0), a.png)


if __name__ == "__main__":
    main()
