"""Pinch-point measurement from reconstructed 3D points, with an uncertainty estimate.

A clearance (door width, hallway width, head height) is the distance between two facing
surfaces: left and right jambs, two walls, floor and door head. Given the 3D points on
each surface we fit a plane to each (RANSAC then least squares) and take the distance
between them along their shared normal.

Uncertainty has two parts, and we report both:
  * within-view: bootstrap over the surface points (sensor noise, plane-fit error);
  * between-view: spread of the estimate across views that see the same pinch point
    (reconstruction inconsistency, usually the larger term).
The combined sd feeds `Measurement(mean, sd)` in the geometry engine. With a single view
the between-view term is unknown, so the sd is a lower bound and is flagged.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import List, Optional, Sequence

import numpy as np


@dataclass
class Plane:
    normal: np.ndarray  # unit normal
    point: np.ndarray  # a point on the plane (centroid of inliers)
    inlier_rms: float  # cm


def fit_plane(points: np.ndarray, iters: int = 300, thresh: float = 1.0,
              rng: Optional[np.random.Generator] = None) -> Plane:
    """Robust plane fit: RANSAC on 3-point samples, then SVD refit on inliers.

    points: (N, 3) in cm. thresh: inlier distance in cm.
    """
    pts = np.asarray(points, dtype=float)
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    if len(pts) < 10:
        raise ValueError(f"Need at least 10 points on a surface, got {len(pts)}.")
    rng = rng or np.random.default_rng(0)
    best = None
    for _ in range(iters):
        a, b, c = pts[rng.choice(len(pts), 3, replace=False)]
        n = np.cross(b - a, c - a)
        norm = np.linalg.norm(n)
        if norm < 1e-9:
            continue
        n /= norm
        inl = np.abs((pts - a) @ n) < thresh
        if best is None or inl.sum() > best.sum():
            best = inl
    inliers = pts[best] if best is not None and best.sum() >= 10 else pts
    centroid = inliers.mean(axis=0)
    _, _, vt = np.linalg.svd(inliers - centroid, full_matrices=False)
    n = vt[-1]
    rms = float(np.sqrt(np.mean(((inliers - centroid) @ n) ** 2)))
    return Plane(n, centroid, rms)


def plane_gap(pa: Plane, pb: Plane) -> float:
    """Distance between two (near-)parallel facing planes along their mean normal."""
    nb = pb.normal if pa.normal @ pb.normal >= 0 else -pb.normal
    n = pa.normal + nb
    n /= np.linalg.norm(n)
    return float(abs(n @ (pb.point - pa.point)))


def parallelism_deg(pa: Plane, pb: Plane) -> float:
    c = abs(float(pa.normal @ pb.normal))
    return float(np.degrees(np.arccos(np.clip(c, -1.0, 1.0))))


@dataclass
class ViewEstimate:
    value_cm: float
    bootstrap_sd_cm: float
    n_points_a: int
    n_points_b: int
    angle_between_surfaces_deg: float
    rms_a_cm: float
    rms_b_cm: float


def _subsample(pts, n, rng):
    pts = np.asarray(pts, dtype=float)
    pts = pts[np.all(np.isfinite(pts), axis=1)]
    return pts[rng.choice(len(pts), n, replace=False)] if len(pts) > n else pts


def measure_gap(points_a: np.ndarray, points_b: np.ndarray, n_boot: int = 200,
                seed: int = 0, max_points: int = 3000) -> ViewEstimate:
    """Gap between two surfaces seen in one view, with a bootstrap sd.

    Surfaces are subsampled to at most `max_points` each; a few thousand points already
    pin a plane to well under a millimetre, and it keeps the bootstrap fast.
    """
    rng = np.random.default_rng(seed)
    points_a, points_b = _subsample(points_a, max_points, rng), _subsample(points_b, max_points, rng)
    pa, pb = fit_plane(points_a, rng=rng), fit_plane(points_b, rng=rng)
    value = plane_gap(pa, pb)
    boots = []
    for _ in range(n_boot):
        ia = rng.integers(0, len(points_a), len(points_a))
        ib = rng.integers(0, len(points_b), len(points_b))
        boots.append(plane_gap(fit_plane(points_a[ia], iters=60, rng=rng),
                               fit_plane(points_b[ib], iters=60, rng=rng)))
    return ViewEstimate(value, float(np.std(boots)), len(points_a), len(points_b),
                        parallelism_deg(pa, pb), pa.inlier_rms, pb.inlier_rms)


@dataclass
class CombinedEstimate:
    mean_cm: float
    sd_cm: float
    within_sd_cm: float
    between_sd_cm: float
    n_views: int
    sd_is_lower_bound: bool
    max_angle_deg: float

    def as_dict(self):
        return asdict(self)


def combine_views(estimates: Sequence[ViewEstimate], scale: float = 1.0,
                  scale_sd: float = 0.0) -> CombinedEstimate:
    """Pool per-view estimates; optionally apply a scale correction (e.g. from ArUco).

    sd^2 = between-view variance + mean within-view variance + (value * scale_sd)^2.
    """
    vals = np.array([e.value_cm for e in estimates]) * scale
    within = float(np.sqrt(np.mean([(e.bootstrap_sd_cm * scale) ** 2 for e in estimates])))
    between = float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0
    mean = float(np.mean(vals))
    sd = float(np.sqrt(between ** 2 + within ** 2 + (mean * scale_sd) ** 2))
    return CombinedEstimate(mean, sd, within, between, len(vals), len(vals) < 2,
                            max(e.angle_between_surfaces_deg for e in estimates))


def points_in_polygon(pts3d: np.ndarray, valid: np.ndarray, polygon: List[List[float]]) -> np.ndarray:
    """3D points of one view whose pixels fall inside a 2D polygon (pixel coordinates)."""
    import cv2  # local import: only needed on the reconstruction machine

    h, w = pts3d.shape[:2]
    mask = np.zeros((h, w), np.uint8)
    cv2.fillPoly(mask, [np.round(np.asarray(polygon)).astype(np.int32)], 1)
    sel = (mask > 0) & valid
    return pts3d[sel].reshape(-1, 3)
