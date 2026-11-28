"""Pressure relief over bony points, and the pressure proxy shown as "comfort" (labelled proxy in the UI).

relief(P) = height * max_c exp(-|P - c|^2 / (2 radius^2)) over centres c: the styloids, the thumb CMC,
any extra points, and clusters of the most convex skin (above the curvature percentile).
pressure proxy (per skin vertex) = convexity in [0, 1] * exp(-clearance / 1.5 mm).
"""
from __future__ import annotations

import numpy as np
import trimesh

from castless.core.types import ReliefParams


def convexity(skin: trimesh.Trimesh) -> np.ndarray:
    """Per-vertex convexity >= 0 from the angle defect (sharp bumps score high)."""
    defect = np.asarray(trimesh.curvature.vertex_defects(skin))
    area = np.zeros(len(skin.vertices))
    np.add.at(area, skin.faces.ravel(), np.repeat(skin.area_faces / 3, 3))
    k = defect / np.maximum(area, 1e-6)
    k[~np.isfinite(k)] = 0
    # boundary vertices of an open scan have large defects: ignore them
    edges = skin.edges_sorted
    uniq, cnt = np.unique(edges, axis=0, return_counts=True)
    bnd = np.unique(uniq[cnt == 1])
    k[bnd] = 0
    # smooth one ring
    nb = skin.vertex_neighbors
    ks = np.array([np.mean(k[n]) if len(n) else 0 for n in nb])
    return np.maximum((k + ks) / 2, 0)


def cluster_centres(P: np.ndarray, eps: float = 6.0, max_n: int = 6) -> list[np.ndarray]:
    out: list[np.ndarray] = []
    left = P.copy()
    while len(left) and len(out) < max_n:
        seed = left[0]
        near = np.linalg.norm(left - seed, axis=1) < eps
        out.append(left[near].mean(0))
        left = left[~near]
    return out


def relief_centres(ctx, p: ReliefParams) -> list[np.ndarray]:
    lm = ctx.lm
    C = [lm["radial_styloid"], lm["ulnar_styloid"], lm["thumb_cmc"]] + [np.array(e, float) for e in p.extra_pts]
    V = np.asarray(ctx.skin_arm.vertices)
    k = _cached_convexity(ctx)
    if (k > 0).sum() > 20:
        thr = np.percentile(k[k > 0], p.curvature_pct)
        hot = V[k > thr]
        C += cluster_centres(hot, eps=6.0)
    # snap each centre to the nearest skin vertex
    return [V[int(np.argmin(np.linalg.norm(V - c, axis=1)))] for c in C]


def _cached_convexity(ctx) -> np.ndarray:
    key = "convexity"
    k = ctx.l2.get(key)
    if k is None:
        k = convexity(ctx.skin_arm)
        ctx.l2.put(key, k)
    return k


def relief_field(P: np.ndarray, centres: list[np.ndarray], p: ReliefParams) -> np.ndarray:
    if not p.on or not centres:
        return np.zeros(len(P), np.float32)
    out = np.zeros(len(P), np.float32)
    for c in centres:
        d2 = np.sum((P - c) ** 2, axis=1)
        np.maximum(out, p.height_mm * np.exp(-d2 / (2 * p.radius_mm ** 2)), out=out)
    return out


def pressure_proxy(convex: np.ndarray, clearance_mm: np.ndarray) -> np.ndarray:
    pos = convex[convex > 0]
    p95 = np.percentile(pos, 95) if len(pos) else 1.0
    k = np.clip(convex / max(p95, 1e-9), 0, 1)
    return (k * np.exp(-np.maximum(clearance_mm, 0) / 1.5)).astype(np.float32)


def skin_pressure(ctx, params=None, with_relief: bool = True) -> np.ndarray:
    """Per skin vertex pressure proxy for the current (or default) design."""
    from castless.core.types import DesignParams

    p = params or DesignParams()
    V = np.asarray(ctx.skin_arm.vertices)
    clearance = np.full(len(V), p.gap_mm, np.float32)
    if with_relief and p.relief.on:
        clearance = clearance + relief_field(V, relief_centres(ctx, p.relief), p.relief)
    return pressure_proxy(_cached_convexity(ctx), clearance)
