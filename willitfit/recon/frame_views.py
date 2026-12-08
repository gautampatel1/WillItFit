"""Show the route in the user's own video frames instead of a map.

For every place worth showing (start, doorway, corridor, turn, tightest spot, end) pick the
video frame that looks at it from a couple of metres back, then draw into that frame, in true
perspective, the walking line on the floor, the opening that was measured, and the item itself
as a box standing where it has to pass.

Everything is projected with the camera position and lens that the reconstruction gave for
that frame, so the drawings sit on the real floor and walls of the picture.
"""
from __future__ import annotations

import base64
import os

import cv2
import numpy as np

ORANGE, BLUE, GREY, PURPLE, GREEN, RED, AMBER = (20, 120, 240), (190, 110, 30), (95, 95, 95), (140, 60, 130), (60, 150, 50), (40, 50, 200), (0, 160, 220)


class Scene:
    def __init__(self, scene_dir, m):
        s = np.load(os.path.join(scene_dir, "scene.npz"), allow_pickle=True)
        self.dir = scene_dir; self.m = m
        self.images, self.pts, self.valid = s["images"], s["pts3d"], s["valid"]
        if "see" in s.files: self.valid = self.valid | s["see"]          # phone walks: every depth reading good enough to tell what is in front of what
        self.K = s["intrinsics"].astype(np.float64); self.poses = s["poses"].astype(np.float64)
        self.names = [str(n) for n in s["names"]]
        self.n, self.H, self.W = self.images.shape[:3]
        c = m["cam"]; self.s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))] * m["res"]   # cm along the route
        self.vcam, self.vs = c, self.s                      # where each frame was taken (map cell, cm along the route)

    # ---- geometry
    def world(self, cx, cy, h=0.0):
        """Map cell (cx, cy) at height h cm above the floor -> point in the reconstruction's own units."""
        m = self.m; a, b, up, floor = m["basis"]
        cx, cy, h = np.broadcast_arrays(np.asarray(cx, float), np.asarray(cy, float), np.asarray(h, float))
        X = m["x0"] + cx * m["res"]; Y = m["y0"] + cy * m["res"]
        return (X[..., None] * a + Y[..., None] * b + (floor + h)[..., None] * up) / m["scale"]

    def project(self, P, v):
        """Points -> (pixel xy in the model's frame size, depth in real cm)."""
        R, t = self.poses[v][:3, :3], self.poses[v][:3, 3]
        pc = (np.atleast_2d(P) - t) @ R
        z = pc[:, 2]; zz = np.where(np.abs(z) < 1e-6, 1e-6, z)
        uv = np.stack([self.K[v][0, 0] * pc[:, 0] / zz + self.K[v][0, 2], self.K[v][1, 1] * pc[:, 1] / zz + self.K[v][1, 2]], 1)
        return uv, z * self.m["scale"]

    def seen_depth(self, v, uv):
        """Depth (real cm) of what the camera actually saw at pixel uv, or nan."""
        x, y = int(round(uv[0])), int(round(uv[1]))
        if not (0 <= x < self.W and 0 <= y < self.H): return np.nan
        y0, y1, x0, x1 = max(0, y - 3), min(self.H, y + 4), max(0, x - 3), min(self.W, x + 4)
        ok = self.valid[v, y0:y1, x0:x1]
        if not ok.any(): return np.nan
        R, t = self.poses[v][:3, :3], self.poses[v][:3, 3]
        z = ((self.pts[v, y0:y1, x0:x1][ok].astype(np.float64) - t) @ R)[:, 2]
        return float(np.median(z) * self.m["scale"])

    # ---- choosing the frame
    def best_view(self, cx, cy, at_cm=None, want=(150.0, 380.0), ideal=230.0, h=90.0, extra=None, face=None):
        """The frame that looks at map cell (cx, cy) from a comfortable distance, walking towards it."""
        P = self.world(cx, cy, h); best, best_score = None, -1e9
        for v in range(self.n):
            uv, z = self.project(P, v); u, w_, z = uv[0, 0], uv[0, 1], z[0]
            if not (want[0] <= z <= want[1]): continue
            if not (0.12 * self.W <= u <= 0.88 * self.W and 0.10 * self.H <= w_ <= 0.92 * self.H): continue
            if extra is not None:        # every extra point (for example the corners of the item) must be in front of the camera
                uve, ze = self.project(extra, v)
                if (ze < 40).any(): continue
                inside = ((uve[:, 0] > -0.15 * self.W) & (uve[:, 0] < 1.15 * self.W) & (uve[:, 1] > -0.15 * self.H) & (uve[:, 1] < 1.15 * self.H)).mean()
                if inside < 0.75: continue
            d = self.seen_depth(v, (u, w_))
            if np.isfinite(d) and d < z - 45: continue           # something stands between the camera and the place
            score = -abs(z - ideal) / 100.0 - 1.5 * abs(u / self.W - 0.5)
            if face is not None:          # look through an opening, not along the wall it is in
                dv = np.array([cx, cy]) - self.vcam[v]; cosang = abs(dv @ face) / (np.linalg.norm(dv) * np.linalg.norm(face) + 1e-9)
                if cosang < 0.4: continue
                score -= 3.0 * (1 - cosang)
            if at_cm is not None:
                behind = self.vs[v] - at_cm                         # > 0: this frame was taken after passing the place
                score -= 0.0 if behind < 0 else 1.0 + behind / 100.0
                score -= max(0.0, (at_cm - self.vs[v]) - 450) / 100.0
            if score > best_score: best, best_score = v, score
        return best

    # ---- the picture
    def canvas(self, v, out_h=960):
        """The sharpest copy of frame v that exists, and the factor from model pixels to canvas pixels."""
        img = None; p = os.path.join(self.dir, "frames", self.names[v])
        if os.path.exists(p):
            big = cv2.imread(p)
            if big is not None and abs(big.shape[1] / big.shape[0] - self.W / self.H) < 0.03:
                small = cv2.resize(big, (self.W, self.H), interpolation=cv2.INTER_AREA)
                if np.abs(small.astype(int) - self.images[v][:, :, ::-1].astype(int)).mean() < 14: img = big   # really the same frame
        if img is None: img = np.ascontiguousarray(self.images[v][:, :, ::-1])
        f = out_h / self.H
        img = cv2.resize(img, (int(round(self.W * f)), out_h), interpolation=cv2.INTER_AREA if img.shape[0] > out_h else cv2.INTER_CUBIC)
        return img, f


class ScanScene:
    """The same pictures for a depth-sensor scan, which has no video: views are drawn from the
    scan itself, as a person walking the route at eye height would see it."""
    W, H, F = 450, 800, 330.0

    def __init__(self, m, step=50.0, eye=150.0, pitch=12.0):
        self.m = m; c = np.asarray(m["cam"], float)
        self.s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))] * m["res"]
        self.eye, self.pitch = eye, pitch
        ts = np.arange(0.0, max(self.s[-1] - 40.0, 1.0), step)
        self.vs = ts; self.vcam = np.stack([np.interp(ts, self.s, c[:, 0]), np.interp(ts, self.s, c[:, 1])], 1)
        self.n = len(ts); self.names = [f"view_{i}" for i in range(self.n)]
        self.K = np.repeat(np.array([[self.F, 0, self.W / 2], [0, self.F, self.H / 2], [0, 0, 1.0]])[None], self.n, 0)
        self.poses = np.zeros((self.n, 4, 4)); self._img = {}
        ax = m.get("up_axis", 1); other = [i for i in range(3) if i != ax]
        for i, t in enumerate(ts):
            a = np.array([np.interp(t, self.s, c[:, 0]), np.interp(t, self.s, c[:, 1])])
            b = np.array([np.interp(min(t + 150, self.s[-1]), self.s, c[:, 0]), np.interp(min(t + 150, self.s[-1]), self.s, c[:, 1])])
            h = (b - a) / (np.linalg.norm(b - a) + 1e-9)
            self.poses[i] = self.pose(a, h)

    def pose(self, cell, h2, eye=None, pitch=None):
        """Camera at map cell `cell`, looking along the 2-D direction h2 (in cells), tipped down a little."""
        m = self.m; ax = m.get("up_axis", 1); other = [i for i in range(3) if i != ax]
        fwd = np.array([h2[0], h2[1], -np.tan(np.radians(self.pitch if pitch is None else pitch))]); fwd /= np.linalg.norm(fwd)
        real = lambda q: np.array([q[[other[0], other[1], ax].index(i)] for i in range(3)])  # noqa: E731   map (X, Y, up) -> the scan's own axes
        back = lambda r: np.array([r[other[0]], r[other[1]], r[ax]])                         # noqa: E731
        right = back(np.cross(real(fwd), real(np.array([0, 0, 1.0])))); right /= np.linalg.norm(right)   # worked out in the scan's own axes so the picture is not mirrored
        down = -back(np.cross(real(right), real(fwd)))
        T = np.eye(4); T[:3, 0], T[:3, 1], T[:3, 2] = right, down, fwd
        T[:3, 3] = [m["x0"] + cell[0] * m["res"], m["y0"] + cell[1] * m["res"], self.eye if eye is None else eye]
        return T

    def world(self, cx, cy, h=0.0):
        m = self.m; cx, cy, h = np.broadcast_arrays(np.asarray(cx, float), np.asarray(cy, float), np.asarray(h, float))
        return np.stack([m["x0"] + cx * m["res"], m["y0"] + cy * m["res"], h], -1)

    def project(self, P, v):
        T = self.poses[v]; pc = (np.atleast_2d(P) - T[:3, 3]) @ T[:3, :3]
        z = pc[:, 2]; zz = np.where(np.abs(z) < 1e-6, 1e-6, z)
        return np.stack([self.F * pc[:, 0] / zz + self.W / 2, self.F * pc[:, 1] / zz + self.H / 2], 1), z

    def render(self, T, W=None, H=None, F=None, reach=900.0, fill=True):
        """Picture and depth of the scan seen from camera T (points drawn nearest-last, gaps closed from the nearer neighbour)."""
        W, H, F = W or self.W, H or self.H, F or self.F
        P, col = self.m["pts3"], self.m["col"]; t = T[:3, 3]
        near = (np.abs(P[:, 0] - t[0]) < reach) & (np.abs(P[:, 1] - t[1]) < reach)
        pc = (P[near] - t.astype(np.float32)) @ T[:3, :3].astype(np.float32); cc = col[near]
        k = pc[:, 2] > 12; pc, cc = pc[k], cc[k]
        u = np.round(F * pc[:, 0] / pc[:, 2] + W / 2).astype(np.int32); w_ = np.round(F * pc[:, 1] / pc[:, 2] + H / 2).astype(np.int32)
        z = pc[:, 2]
        # each point is drawn as large as the patch of surface it stands for, so near walls are solid, not speckled
        spacing = float(np.sqrt(self.m.get("mesh_area_m2", 100.0) * 1e4 / max(len(P), 1)))
        size = np.clip(np.ceil(1.4 * F * spacing / z), 1, 7).astype(np.int32)
        U, V_, Z, C = [u], [w_], [z], [cc]
        for kk in range(2, 8):
            sel = size >= kk
            if not sel.any(): break
            for dx in range(kk):
                for dy in range(kk):
                    if dx < kk - 1 and dy < kk - 1: continue      # the smaller square was already added
                    U.append(u[sel] + dx - kk // 2); V_.append(w_[sel] + dy - kk // 2); Z.append(z[sel]); C.append(cc[sel])
        u, w_, z, cc = np.concatenate(U), np.concatenate(V_), np.concatenate(Z), np.concatenate(C)
        k = (u >= 0) & (u < W) & (w_ >= 0) & (w_ < H); u, w_, z, cc = u[k], w_[k], z[k], cc[k]
        order = np.argsort(-z); lin = (w_ * W + u)[order]
        img = np.zeros((H * W, 3), np.uint8); D = np.full(H * W, 1e9, np.float32)
        img[lin] = cc[order]; D[lin] = z[order]
        img = img.reshape(H, W, 3); D = D.reshape(H, W)
        for _ in range(3):        # a far point showing through a gap in a near surface is replaced by its nearest neighbour
            Dm = cv2.erode(D, np.ones((3, 3), np.uint8)); fix = (D > Dm * 1.06 + 3) & (Dm < 1e8)
            new = img.copy()
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dy == 0 and dx == 0: continue
                    Ds = np.roll(D, (dy, dx), (0, 1)); hit = fix & (Ds == Dm)
                    new[hit] = np.roll(img, (dy, dx), (0, 1))[hit]
            img = new; D = np.where(fix, Dm, D)
        empty = D > 1e8
        img = cv2.bilateralFilter(img, 5, 30, 3)
        if empty.any() and fill:      # parts the scan never captured: carried on softly from what is next to them, instead of blank holes
            if empty.mean() < 0.97:
                small = cv2.resize(img, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA); hole = cv2.resize(empty.astype(np.uint8), (small.shape[1], small.shape[0]), interpolation=cv2.INTER_NEAREST)
                hole = cv2.dilate(hole, np.ones((3, 3), np.uint8))
                fill = cv2.GaussianBlur(cv2.inpaint(small, hole, 6, cv2.INPAINT_TELEA), (0, 0), 4)
                fill = cv2.resize(fill, (W, H), interpolation=cv2.INTER_LINEAR)
                soft = cv2.GaussianBlur(empty.astype(np.float32), (0, 0), 2.5)[..., None]
                img = (img * (1 - soft) + fill * soft).astype(np.uint8); img[empty] = fill[empty]
            else: img[empty] = (228, 231, 236)
        return np.ascontiguousarray(img[:, :, ::-1]), np.where(D > 1e8, np.nan, D)

    def _view(self, v):
        if v not in self._img:
            if len(self._img) > 40: self._img.clear()
            self._img[v] = self.render(self.poses[v])
        return self._img[v]

    def seen_depth(self, v, uv):
        x, y = int(round(uv[0])), int(round(uv[1]))
        if not (0 <= x < self.W and 0 <= y < self.H): return np.nan
        d = self._view(v)[1][max(0, y - 2):y + 3, max(0, x - 2):x + 3]; d = d[np.isfinite(d)]
        return float(np.median(d)) if len(d) else np.nan

    best_view = Scene.best_view

    def canvas(self, v, out_h=None):
        return self._view(v)[0].copy(), 1.0

    def look(self, cell, towards=None, W=760, H=500, F=340.0):
        """An ordinary wide photo-like view from map cell `cell` at eye height, looking towards another cell
        (or, with none given, the way with the most open floor)."""
        cell = np.asarray(cell, float)
        if towards is None:
            from .scene_planner import blocked_for_height
            B = blocked_for_height(self.m, 150.0); best = (-1, np.array([1.0, 0.0]))
            for ang in np.arange(0, 360, 10):
                d = np.array([np.cos(np.radians(ang)), np.sin(np.radians(ang))]); k = 0
                while k < 400:
                    q = cell + d * (k + 1); x, y = int(round(q[0])), int(round(q[1]))
                    if not (0 <= y < B.shape[0] and 0 <= x < B.shape[1]) or B[y, x]: break
                    k += 1
                if k > best[0]: best = (k, d)
            h = best[1]
        else:
            h = np.asarray(towards, float) - cell; h = h / (np.linalg.norm(h) + 1e-9)
        # turn a little either way if that shows much more of what the scan captured
        best = (1e9, h)
        for ang in (0, -25, 25, -50, 50, -75, 75):
            c_, s_ = np.cos(np.radians(ang)), np.sin(np.radians(ang)); hh = np.array([c_ * h[0] - s_ * h[1], s_ * h[0] + c_ * h[1]])
            D = self.render(self.pose(cell, hh, pitch=8.0), W // 4, H // 4, F / 4, fill=False)[1]
            score = float(np.isnan(D).mean()) + abs(ang) / 300.0
            if score < best[0]: best = (score, hh)
        return self.render(self.pose(cell, best[1], pitch=8.0), W, H, F)[0]

    def panorama(self, cell, W=1440, H=360):
        """All the way round from one spot at eye height, as one wide picture (left edge and right edge meet)."""
        m = self.m; P, col = m["pts3"], m["col"]; t = np.array([m["x0"] + cell[0] * m["res"], m["y0"] + cell[1] * m["res"], self.eye], np.float32)
        near = (np.abs(P[:, 0] - t[0]) < 900) & (np.abs(P[:, 1] - t[1]) < 900); d = P[near] - t; cc = col[near]
        r = np.hypot(d[:, 0], d[:, 1]); k = r > 15; d, cc, r = d[k], cc[k], r[k]
        ax = m.get("up_axis", 1); sign = -1.0 if ax == 1 else 1.0          # keep left and right the way they are in the room
        f = W / (2 * np.pi)
        u = ((sign * np.arctan2(d[:, 1], d[:, 0]) + np.pi) * f).astype(np.int32) % W; w_ = np.round(H * 0.45 - f * d[:, 2] / r).astype(np.int32)
        k = (w_ >= 0) & (w_ < H); u, w_, r, cc = u[k], w_[k], r[k], cc[k]
        order = np.argsort(-r); lin = (w_ * W + u)[order]
        img = np.zeros((H * W, 3), np.uint8); D = np.full(H * W, 1e9, np.float32); img[lin] = cc[order]; D[lin] = r[order]
        img = img.reshape(H, W, 3); D = D.reshape(H, W)
        for _ in range(3):
            Dm = cv2.erode(D, np.ones((3, 3), np.uint8)); fix = (D > Dm * 1.06 + 3) & (Dm < 1e8); new = img.copy()
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dy == 0 and dx == 0: continue
                    hit = fix & (np.roll(D, (dy, dx), (0, 1)) == Dm); new[hit] = np.roll(img, (dy, dx), (0, 1))[hit]
            img = new; D = np.where(fix, Dm, D)
        img[D > 1e8] = (228, 231, 236)
        return np.ascontiguousarray(img[:, :, ::-1])


def _blend(img, poly, colour, alpha):
    over = img.copy(); cv2.fillPoly(over, [np.round(poly).astype(np.int32)], colour, cv2.LINE_AA)
    cv2.addWeighted(over, alpha, img, 1 - alpha, 0, img)


def _label(img, xy, text, colour, placed, scale=0.62):
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
    x0 = int(min(max(8, xy[0] - tw / 2), img.shape[1] - tw - 14))
    for dy in (0, -34, 34, -68, 68, -102, 102, -136, 136):
        y0 = int(min(max(th + 16, xy[1] + dy), img.shape[0] - 12)); box = (x0 - 8, y0 - th - 10, x0 + tw + 8, y0 + 8)
        if not any(box[0] < q[2] and q[0] < box[2] and box[1] < q[3] and q[1] < box[3] for q in placed): break
    placed.append(box)
    cv2.rectangle(img, (box[0], box[1]), (box[2], box[3]), colour, -1, cv2.LINE_AA); cv2.rectangle(img, (box[0], box[1]), (box[2], box[3]), (255, 255, 255), 1, cv2.LINE_AA)
    cv2.putText(img, text, (x0, y0), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 2, cv2.LINE_AA)


def _clip_near(P0, z0, P1, z1, near=25.0):
    """Cut a 3-D segment at the near plane; returns the two end points or None."""
    if z0 < near and z1 < near: return None
    if z0 < near: P0 = P1 + (P0 - P1) * ((z1 - near) / (z1 - z0))
    if z1 < near: P1 = P0 + (P1 - P0) * ((z0 - near) / (z0 - z1))
    return P0, P1


def draw_route(S, img, f, v, ahead=(-50.0, 700.0)):
    """The walking line, laid on the floor ahead of the camera, hidden where a wall is in the way."""
    c = S.m["cam"]; cs_ = S.s; here = S.vs[v]
    if S.m.get("path") is not None:          # the straightened line that the map shows too
        c = np.asarray(S.m["path"], float); cs_ = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))] * S.m["res"]
        here = float(cs_[int(np.argmin(np.linalg.norm(c - S.vcam[v], axis=1)))])
    sel = np.where((cs_ >= here + ahead[0]) & (cs_ <= here + ahead[1]))[0]
    if len(sel) < 2: return
    # resample every 10 cm for a smooth ribbon
    t = np.arange(cs_[sel[0]], cs_[sel[-1]], 10.0); xs = np.interp(t, cs_[sel], c[sel, 0]); ys = np.interp(t, cs_[sel], c[sel, 1])
    P = S.world(xs, ys, 0.0); uv, z = S.project(P, v); over = img.copy(); drew = False
    for i in range(len(t) - 1):
        if z[i] < 60 or z[i + 1] < 60: continue
        d = S.seen_depth(v, uv[i])
        if np.isfinite(d) and d < z[i] - 60: continue
        th = int(np.clip(22.0 * S.K[v][0, 0] * f / z[i], 3, 60))      # a ribbon about 22 cm wide on the floor
        cv2.line(over, tuple(np.round(uv[i] * f).astype(int)), tuple(np.round(uv[i + 1] * f).astype(int)), ORANGE, th, cv2.LINE_AA); drew = True
    if drew: cv2.addWeighted(over, 0.55, img, 0.45, 0, img)


def _quad(S, v, f, pts):
    uv, z = S.project(np.asarray(pts), v)
    return (uv * f, z) if (z > 25).all() else (None, z)


def draw_opening(S, img, f, v, mk, placed, colour=BLUE, top=203.0):
    """A doorway: the opening shaded, its width written across it."""
    d = np.array(mk["dir"]); half = mk["width"] / 2 / S.m["res"]; c = np.array([mk["x"], mk["y"]])
    a, b = c - d * half, c + d * half
    q, z = _quad(S, v, f, [S.world(a[0], a[1], 0), S.world(b[0], b[1], 0), S.world(b[0], b[1], top), S.world(a[0], a[1], top)])
    if q is None: return False
    _blend(img, q, colour, 0.22); cv2.polylines(img, [np.round(q).astype(np.int32)], True, colour, 3, cv2.LINE_AA)
    m0, m1 = (q[0] * 0.45 + q[3] * 0.55), (q[1] * 0.45 + q[2] * 0.55)
    cv2.arrowedLine(img, tuple(np.round(m0).astype(int)), tuple(np.round(m1).astype(int)), (255, 255, 255), 2, cv2.LINE_AA, tipLength=0.08)
    cv2.arrowedLine(img, tuple(np.round(m1).astype(int)), tuple(np.round(m0).astype(int)), (255, 255, 255), 2, cv2.LINE_AA, tipLength=0.08)
    _label(img, (m0 + m1) / 2 - [0, 22], f"about {mk['width']:.0f} cm wide", colour, placed)
    return True


def draw_width(S, img, f, v, c, normal, width, placed, colour=GREY, h=5.0):
    """A corridor: an arrow across the floor from wall to wall."""
    half = width / 2 / S.m["res"]; a, b = c - normal * half, c + normal * half
    q, z = _quad(S, v, f, [S.world(a[0], a[1], h), S.world(b[0], b[1], h)])
    if q is None: return False
    p0, p1 = tuple(np.round(q[0]).astype(int)), tuple(np.round(q[1]).astype(int))
    cv2.line(img, p0, p1, (255, 255, 255), 6, cv2.LINE_AA); cv2.line(img, p0, p1, colour, 3, cv2.LINE_AA)
    for p in (p0, p1): cv2.circle(img, p, 7, (255, 255, 255), -1, cv2.LINE_AA); cv2.circle(img, p, 5, colour, -1, cv2.LINE_AA)
    _label(img, (q[0] + q[1]) / 2 - [0, 26], f"about {width:.0f} cm wide", colour, placed)
    return True


def box_corners(S, c, heading, foot, up_dim, lift=8.0):
    """Corners of the item standing at map cell c, long side along the walking direction."""
    w, l = sorted(foot); t = heading / (np.linalg.norm(heading) + 1e-9); n = np.array([-t[1], t[0]]); r = S.m["res"]
    base = [c + (sx * l / 2 * t + sy * w / 2 * n) / r for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    return np.array([S.world(p[0], p[1], lift) for p in base] + [S.world(p[0], p[1], lift + up_dim) for p in base])


def draw_box(S, img, f, v, corners, colour, placed, text):
    """The item as a see-through box with solid edges."""
    uv, z = S.project(corners, v)
    if (z < 25).all(): return False
    if (z > 25).all():
        hull = cv2.convexHull(np.round(uv * f).astype(np.int32)); _blend(img, hull[:, 0, :], colour, 0.20)
    R, t = S.poses[v][:3, :3], S.poses[v][:3, 3]
    for i, j in ((0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4), (0, 4), (1, 5), (2, 6), (3, 7)):
        seg = _clip_near(corners[i], z[i] / S.m.get("scale", 1.0), corners[j], z[j] / S.m.get("scale", 1.0), 25.0 / S.m.get("scale", 1.0))
        if seg is None: continue
        q, _ = S.project(np.array(seg), v)
        p0, p1 = tuple(np.round(q[0] * f).astype(int)), tuple(np.round(q[1] * f).astype(int))
        cv2.line(img, p0, p1, (255, 255, 255), 5, cv2.LINE_AA); cv2.line(img, p0, p1, colour, 3, cv2.LINE_AA)
    ok = z > 25
    top = (uv[ok] * f); _label(img, (top[:, 0].mean(), top[:, 1].min() - 26), text, colour, placed, 0.66)
    return True


def _heading(S, at_cm, span=60.0):
    c = S.m["cam"]; a = np.array([np.interp(at_cm - span, S.s, c[:, 0]), np.interp(at_cm - span, S.s, c[:, 1])])
    b = np.array([np.interp(at_cm + span, S.s, c[:, 0]), np.interp(at_cm + span, S.s, c[:, 1])])
    return b - a


def _jpg(img):
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 86]); return base64.b64encode(buf.tobytes()).decode()


def _walls(S, c, n, max_cm=300.0):
    """From map cell c, step sideways (along n and against it) until a wall is met; returns the two cells."""
    from .scene_planner import blocked_for_height
    if "_blk100" not in S.m: S.m["_blk100"] = blocked_for_height(S.m, 100.0)
    B = S.m["_blk100"]; out = []
    for sg in (-1, 1):
        p = np.array(c, float); k = 0
        while k * S.m["res"] < max_cm:
            q = p + sg * n; x, y = int(round(q[0])), int(round(q[1]))
            if not (0 <= y < B.shape[0] and 0 <= x < B.shape[1]) or B[y, x]: break
            p = q; k += 1
        out.append(p)
    return out


def walk(scene_dir, m, marks, spot, foot, up_dim, verdict, margin, start, goal, item="Your item"):
    """Ordered picture cards for the route. Each: title, text, at_m, jpg (base64), tight."""
    S = scene_dir if not isinstance(scene_dir, str) else Scene(scene_dir, m); c = m["cam"]
    col = GREEN if verdict == "fits" else RED if verdict == "no" else AMBER
    s_of = lambda p: float(S.s[int(np.argmin(np.linalg.norm(c - np.asarray(p), axis=1)))])  # noqa: E731
    s0, s1 = s_of(start), s_of(goal)
    doors_at = [mk["at_m"] * 100.0 for mk in marks if mk["kind"] == "doorway" and mk.get("at_m") is not None]
    stops = [dict(kind="start", x=float(start[0]), y=float(start[1]), at=s0, title="Start")]
    for mk in marks:
        if mk.get("at_m") is None: continue
        at = mk["at_m"] * 100.0
        if mk["kind"] == "corridor" and any(abs(at - d) < 130 for d in doors_at): continue     # the doorway picture already shows it
        if mk["kind"] == "corridor" and mk.get("width", 0) > 120 and not (spot and spot.get("at_m") is not None and abs(spot["at_m"] * 100 - at) < 110): continue   # wide passages need no picture
        stops.append(dict(mk, at=float(np.clip(at, s0 + 1, s1 - 1)), title=mk["text"].split("  ")[0].capitalize()))
    stops.append(dict(kind="end", x=float(goal[0]), y=float(goal[1]), at=s1, title="End"))
    stops.sort(key=lambda x: x["at"])
    sp_at = spot["at_m"] * 100.0 if spot and spot.get("at_m") is not None else None
    host = None
    if sp_at is not None:       # show the item at the landmark it is squeezing through, if there is one close by
        near = [x for x in stops if x["kind"] in ("doorway", "corridor") and abs(x["at"] - sp_at) < 110]
        if near: host = min(near, key=lambda x: (x["kind"] != "doorway", abs(x["at"] - sp_at)))
        else:
            host = dict(kind="spot", x=spot["x"], y=spot["y"], at=sp_at, title="Tightest spot"); stops.append(host); stops.sort(key=lambda x: x["at"])
    room = ("about %.0f cm to spare each side" % margin) if margin >= 1 else ("less than 1 cm to spare" if margin >= 0 else "about %.0f cm too big each side" % -margin)
    # 1. a frame for every stop
    for st in stops:
        at = st["at"]; st["tight"] = st is host; st["corners"] = None; face = None
        if st["kind"] == "doorway":
            d = np.array(st["dir"]); face = np.array([-d[1], d[0]])
        if st["tight"]:
            hd = face if face is not None else _heading(S, at)
            if face is not None and hd @ _heading(S, at) < 0: hd = -hd
            hd = hd / (np.linalg.norm(hd) + 1e-9); ctr = np.array([st["x"], st["y"]])
            if st["kind"] == "doorway": ctr = ctr + hd * (max(foot) / 2 + 5) / m["res"]      # shown just through the opening, so the whole item is in view
            st["corners"] = box_corners(S, ctr, hd, foot, up_dim)
            st["box"] = dict(x=float(ctr[0]), y=float(ctr[1]), hx=float(hd[0]), hy=float(hd[1]))
        v = S.best_view(st["x"], st["y"], at_cm=at, extra=st["corners"], face=face, want=(170.0, 420.0) if st["tight"] else (130.0, 380.0), ideal=280.0 if st["tight"] else 230.0)
        if v is None and st["tight"]: v = S.best_view(st["x"], st["y"], at_cm=at, face=face, want=(120.0, 520.0), ideal=280.0)
        if v is None: v = S.best_view(st["x"], st["y"], at_cm=at, want=(90.0, 600.0))
        st["seen"] = v is not None
        st["v"] = int(v) if v is not None else int(np.argmin(np.abs(S.vs - max(0.0, at - 150.0))))
    # 2. stops that share a frame share a picture
    groups = []
    for st in stops:
        if groups and groups[-1][0]["v"] == st["v"]: groups[-1].append(st)
        else: groups.append([st])
    cards = []
    for g in groups:
        v = g[0]["v"]; img, f = S.canvas(v); placed = []; tight = any(st["tight"] for st in g)
        draw_route(S, img, f, v)
        for st in g:
            if not st["seen"]: continue
            at = st["at"]
            if st["kind"] == "doorway": draw_opening(S, img, f, v, st, placed)
            elif st["kind"] == "corridor":
                hd = _heading(S, at); n = np.array([-hd[1], hd[0]]) / (np.linalg.norm(hd) + 1e-9)
                a, b = _walls(S, np.array([st["x"], st["y"]]), n); wd = float(np.linalg.norm(b - a) * m["res"])
                draw_width(S, img, f, v, (a + b) / 2, n, wd, placed)
            if st["kind"] in ("start", "end", "turn"):
                uv, z = S.project(S.world(st["x"], st["y"], 0.0), v)
                d_ = S.seen_depth(v, uv[0]) if z[0] > 40 else np.nan
                if np.isfinite(d_) and d_ < z[0] - 60:          # the place is behind a wall in this picture: say so instead of pinning the wall
                    if st["kind"] in ("start", "end"): st["seen"] = False
                elif z[0] > 40:
                    p = uv[0] * f; colr = {"start": GREEN, "end": RED, "turn": PURPLE}[st["kind"]]
                    if -50 < p[0] < img.shape[1] + 50 and 0 < p[1] < img.shape[0] + 200:
                        p[1] = min(p[1], img.shape[0] - 30)
                        cv2.circle(img, tuple(np.round(p).astype(int)), 13, (255, 255, 255), -1, cv2.LINE_AA); cv2.circle(img, tuple(np.round(p).astype(int)), 10, colr, -1, cv2.LINE_AA)
                        _label(img, p - [0, 40], st.get("text", st["title"].upper()), colr, placed)
        for st in g:
            if st["kind"] in ("start", "end") and not st["seen"]:
                _label(img, (img.shape[1] / 2, img.shape[0] - 40), "START: you are standing here" if st["kind"] == "start" else "END: you are standing here", GREEN if st["kind"] == "start" else RED, placed)
        for st in g:
            if st["corners"] is not None and st["seen"]: draw_box(S, img, f, v, st["corners"], col, placed, f"{item}: {room}")
        names = [st["title"] for st in g]
        head = " + ".join(n.upper() for n in names) + ("  -  TIGHTEST SPOT" if tight and "Tightest spot" not in names else "")
        bar = np.full((54, img.shape[1], 3), col if tight else (61, 33, 20), np.uint8)
        fs = 0.72
        while cv2.getTextSize(head, cv2.FONT_HERSHEY_SIMPLEX, fs, 2)[0][0] > img.shape[1] - 24 and fs > 0.4: fs -= 0.04
        cv2.putText(bar, head, (14, 35), cv2.FONT_HERSHEY_SIMPLEX, fs, (255, 255, 255), 2, cv2.LINE_AA)
        img = np.vstack([bar, img])
        text = "; ".join(st.get("text", st["title"]).replace("  ", ", ").capitalize() for st in g if st["kind"] not in ("start", "end") or len(g) == 1) or names[0]
        cards.append(dict(kind=g[-1]["kind"], title=" + ".join(names), text=text + (f". {item}: {room} here." if tight else ""), at_m=round(g[0]["at"] / 100.0, 1),
                          view=v, tight=bool(tight), seen=all(st["seen"] for st in g), jpg=_jpg(img),
                          pin=[float(g[-1]["x"]), float(g[-1]["y"])] if g[0]["kind"] == "start" and len(g) > 1 else [float(g[0]["x"]), float(g[0]["y"])],
                          box=next((st["box"] for st in g if st.get("box")), None), room=room))
    return cards
