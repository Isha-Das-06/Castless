"""Vent hole images in unwrapped (z, s) arm space (plan section 9, "Voronoi vents").

Each pattern returns ``hole`` in mm per pixel: > 0 inside a hole (material removed), < 0 solid.
Cell size follows the support map: well-supported areas get small cells and thick struts, open
areas big cells. Pixels with support > 0.8 (trim edges, strap slots, wrist band, relief, name,
stickers) are always solid.
"""
from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree

from castless.core.types import VentParams


def hex_lattice(lo: np.ndarray, hi: np.ndarray, spacing: float) -> np.ndarray:
    dy = spacing * np.sqrt(3) / 2
    rows = np.arange(lo[1] - spacing, hi[1] + spacing, dy)
    pts = []
    for k, y in enumerate(rows):
        xs = np.arange(lo[0] - spacing, hi[0] + spacing, spacing) + (spacing / 2 if k % 2 else 0)
        pts.append(np.column_stack([xs, np.full(len(xs), y)]))
    return np.vstack(pts)


def variable_poisson(radius_at, lo: np.ndarray, hi: np.ndarray, rng: np.random.Generator,
                     tries: int = 6000) -> np.ndarray:
    """Dart throwing: a candidate is kept if it is farther than the local cell size from every seed."""
    cand = rng.uniform(lo, hi, (tries, 2))
    r = radius_at(cand)
    order = np.argsort(r)  # place small cells first so dense areas fill
    seeds: list[np.ndarray] = []
    radii: list[float] = []
    grid: dict[tuple[int, int], list[int]] = {}
    cell = max(float(np.min(r)), 1.0)
    for i in order:
        p, ri = cand[i], r[i]
        gx, gy = int(p[0] // cell), int(p[1] // cell)
        reach = int(np.ceil(max(ri, max(radii, default=ri)) / cell)) + 1
        ok = True
        for ix in range(gx - reach, gx + reach + 1):
            for iy in range(gy - reach, gy + reach + 1):
                for j in grid.get((ix, iy), ()):
                    if np.hypot(*(seeds[j] - p)) < max(ri, radii[j]):
                        ok = False
                        break
                if not ok:
                    break
            if not ok:
                break
        if ok:
            grid.setdefault((gx, gy), []).append(len(seeds))
            seeds.append(p)
            radii.append(ri)
    return np.array(seeds) if seeds else np.zeros((0, 2))


def _star_m(q: np.ndarray, points: int = 5) -> np.ndarray:
    """0 along a star tip direction, 1 halfway between tips."""
    ang = np.arctan2(q[:, 1], q[:, 0])
    k = np.pi / points
    return np.abs(((ang + np.pi / 2) % (2 * k)) - k) / k


def vent_image(Zs: np.ndarray, S: np.ndarray, support: np.ndarray, p: VentParams,
               strokes: list[np.ndarray] | None = None) -> tuple[np.ndarray, int]:
    """``Zs``, ``S``: pixel-centre coordinates (mm) of the (z, s) image; returns (hole_mm, n_cells)."""
    if not p.on:
        return np.full(Zs.shape, -1.0, np.float32), 0
    pts = np.column_stack([Zs.ravel(), S.ravel()])
    sup = support.ravel()
    inside = sup < 0.8
    if not inside.any():
        return np.full(Zs.shape, -1.0, np.float32), 0
    lo, hi = pts[inside].min(0), pts[inside].max(0)
    cell = lambda s: p.cell_max_mm + (p.cell_min_mm - p.cell_max_mm) * np.clip(  # noqa: E731
        (1 - p.airflow) * 0.5 + s * 0.5, 0, 1)
    strut = p.min_strut_mm + (1 - p.airflow) * 3.0 * sup
    rng = np.random.default_rng(p.seed)
    hole = np.full(len(pts), -1.0)
    n_cells = 0
    if p.pattern == "marker" and strokes:
        from scipy.ndimage import distance_transform_edt

        # marker strokes become vent slots of width ~ 2 struts along the drawn line
        dz = Zs[1, 0] - Zs[0, 0] if Zs.shape[0] > 1 else 0.5
        mask = np.zeros(Zs.shape, bool)
        for st in strokes:
            for a, b in zip(st[:-1], st[1:]):
                n = int(max(np.hypot(*(b - a)) / (dz / 2), 2))
                line = a + (b - a) * np.linspace(0, 1, n)[:, None]
                iz = np.clip(((line[:, 0] - Zs[0, 0]) / dz).round().astype(int), 0, Zs.shape[0] - 1)
                js = np.clip(((line[:, 1] - S[0, 0]) / dz).round().astype(int), 0, Zs.shape[1] - 1)
                mask[iz, js] = True
        d = distance_transform_edt(~mask) * dz
        hole = (2.0 - d).ravel()
        n_cells = len(strokes)
    else:
        if p.pattern in ("honeycomb", "scales"):
            seeds = hex_lattice(lo, hi, float(np.mean(cell(sup[inside]))))
        else:
            tree_sup = cKDTree(pts[inside])

            def radius_at(c):
                _, j = tree_sup.query(c)
                return cell(sup[inside][j])

            seeds = variable_poisson(radius_at, lo, hi, rng)
        if len(seeds) < 2:
            return np.full(Zs.shape, -1.0, np.float32), 0
        tree = cKDTree(seeds)
        d, i = tree.query(pts, k=2)
        s1, s2 = seeds[i[:, 0]], seeds[i[:, 1]]
        if p.pattern in ("voronoi", "honeycomb"):
            edge = (d[:, 1] ** 2 - d[:, 0] ** 2) / (2 * np.linalg.norm(s2 - s1, axis=1))  # distance to bisector
            hole = edge - strut / 2
        elif p.pattern == "scales":
            r = 0.5 * np.linalg.norm(s2 - s1, axis=1) - strut / 2
            hole = r - d[:, 0]
        elif p.pattern == "stars":
            r = 0.5 * np.linalg.norm(s2 - s1, axis=1) - strut / 2
            q = pts - s1
            hole = r * (1 - 0.55 * _star_m(q)) - np.hypot(q[:, 0], q[:, 1])
        n_cells = int(len(np.unique(i[:, 0][(hole > 0) & inside])))
    hole = np.where(sup > 0.8, -1.0, hole)
    return hole.reshape(Zs.shape).astype(np.float32), n_cells
