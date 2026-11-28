"""Top / bottom / whole arm for the Scan view.

The phone only sees what faces it. With the forearm flat on the table the volar (palm) side is
hidden, so each open cross-section is completed with the same ellipse arc the volume measurement
uses (``measure.completion_arc``); those arcs, stacked along z, are the *estimated* underside. With
the arm propped up (on books or mugs) the sections close and the underside is scanned for real.

``arm_parts`` returns the scanned skin plus the estimated patch, a per-vertex ``estimated`` flag and
a per-face ``lower`` flag (below the section centre), so the server can cut out the top, the bottom
or the whole arm.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import trimesh

from castless.geometry.measure import _longest_loop, completion_arc


@dataclass
class ArmParts:
    V: np.ndarray  # (n, 3) skin vertices then patch vertices
    F: np.ndarray  # (m, 3)
    estimated: np.ndarray  # (n,) float32, 1 on the estimated patch
    lower: np.ndarray  # (m,) bool, face below the section centre
    estimated_pct: float  # share of the lower surface that is estimated, by area
    estimated_area_cm2: float


def estimate_underside(skin: trimesh.Trimesh, table_y: float, dz: float = 2.0, n_arc: int = 40,
                       min_gap_mm: float = 2.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Estimated patch (V, F) and the section centre (z, cy) per used slice."""
    z_lo, z_hi = float(skin.vertices[:, 2].min()) + dz / 2, float(skin.vertices[:, 2].max()) - dz / 2
    zs = np.arange(z_lo, z_hi, dz)
    arcs: list[np.ndarray | None] = []
    centres = []
    for z in zs:
        loop = _longest_loop(skin, float(z))
        arc = None
        if loop is not None and not loop[1]:
            pts = loop[0]
            if np.linalg.norm(pts[0] - pts[-1]) >= min_gap_mm:  # a real opening, not a tiny tear
                arc = completion_arc(pts, table_y, n_arc, forearm=z >= 0)
            if arc is not None and arc[0, 0] > arc[-1, 0]:
                arc = arc[::-1]  # consistent left-to-right order so strips do not twist
        arcs.append(arc)
        if loop is not None:
            centres.append((z, float(loop[0][:, 1].mean())))
    V, F = [], []
    base: list[int | None] = []
    count = 0
    for z, arc in zip(zs, arcs):
        if arc is None:
            base.append(None)
            continue
        base.append(count)
        V.append(np.column_stack([arc, np.full(len(arc), z)]))
        count += len(arc)
    for i in range(len(zs) - 1):
        b0, b1 = base[i], base[i + 1]
        if b0 is None or b1 is None:
            continue
        k = np.arange(n_arc - 1)
        F.append(np.column_stack([b0 + k, b1 + k, b0 + k + 1]))
        F.append(np.column_stack([b0 + k + 1, b1 + k, b1 + k + 1]))
    if not F:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64), np.array(centres)
    Vp, Fp = np.vstack(V), np.vstack(F).astype(np.int64)
    # outward normals point away from the arm: flip if most faces look inward
    tri = Vp[Fp]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    cen = tri.mean(axis=1)
    cy = np.interp(cen[:, 2], *np.array(centres).T) if len(centres) else cen[:, 1]
    if np.mean(n[:, 1] * (cen[:, 1] - cy)) < 0:
        Fp = Fp[:, ::-1]
    return Vp, Fp, np.array(centres)


def arm_parts(skin: trimesh.Trimesh, table_y: float) -> ArmParts:
    Vs, Fs = np.asarray(skin.vertices, float), np.asarray(skin.faces, np.int64)
    Vp, Fp, centres = estimate_underside(skin, table_y)
    V = np.vstack([Vs, Vp]) if len(Vp) else Vs
    F = np.vstack([Fs, Fp + len(Vs)]) if len(Fp) else Fs
    est = np.zeros(len(V), np.float32)
    est[len(Vs):] = 1.0
    cen = V[F].mean(axis=1)
    cy = np.interp(cen[:, 2], *centres.T) if len(centres) else np.full(len(F), np.median(Vs[:, 1]))
    lower = cen[:, 1] < cy
    lower[len(Fs):] = True  # the estimated patch is underside by construction
    tri = V[F]
    area = 0.5 * np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    est_area = float(area[len(Fs):].sum())
    low_area = float(area[lower].sum())
    pct = 100.0 * est_area / low_area if low_area > 0 else 0.0
    return ArmParts(V, F, est, lower, round(pct, 1), round(est_area / 100.0, 1))


def select(parts: ArmParts, part: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(V, F, estimated) for "top", "bottom", "total" or "estimated" (the patch alone), with unused
    vertices dropped."""
    if part == "top":
        keep = ~parts.lower
    elif part == "bottom":
        keep = parts.lower
    elif part == "estimated":
        keep = parts.estimated[parts.F].all(axis=1) > 0
    else:
        keep = np.ones(len(parts.F), bool)
    F = parts.F[keep]
    used = np.unique(F)
    remap = np.full(len(parts.V), -1, np.int64)
    remap[used] = np.arange(len(used))
    return parts.V[used], remap[F], parts.estimated[used]
