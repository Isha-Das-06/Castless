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
                       min_gap_mm: float = 2.0, trim_mm: float = 10.0,
                       hand_z: float = 5.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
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
            # forearm and wrist only: the hand lies flat on the table (nothing hidden to fill), and the
            # thumb/hand sections have odd shapes whose ellipse fits shot out as spikes on a real scan
            if z >= hand_z and np.linalg.norm(pts[0] - pts[-1]) >= min_gap_mm:  # a real opening, not a tear
                arc = completion_arc(pts, table_y, n_arc, forearm=True)
                if arc is not None and not _plausible(arc, pts, table_y):
                    arc = None
            if arc is not None and arc[0, 0] > arc[-1, 0]:
                arc = arc[::-1]  # consistent left-to-right order so strips do not twist
        arcs.append(arc)
        if loop is not None:
            centres.append((z, float(loop[0][:, 1].mean())))
    arcs = _smooth_runs(zs, arcs, trim_mm=trim_mm)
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


def _plausible(arc: np.ndarray, pts: np.ndarray, table_y: float) -> bool:
    """An underside arc must stay under the scanned top and close to the scanned width."""
    top = float(pts[:, 1].max())
    x_lo, x_hi = float(pts[:, 0].min()), float(pts[:, 0].max())
    w = max(x_hi - x_lo, 1.0)
    return bool(arc[:, 1].max() <= top + 1.0 and arc[:, 1].min() >= table_y - 1.0
                and arc[:, 0].min() >= x_lo - 0.3 * w and arc[:, 0].max() <= x_hi + 0.3 * w)


def _tuck(arc: np.ndarray, inset_mm: float = 1.5) -> np.ndarray:
    """Move a smoothed arc slightly inwards: where it meets the scanned surface it then sits just
    inside it instead of poking through as blue blobs."""
    c = arc.mean(axis=0)
    d = c - arc
    n = np.linalg.norm(d, axis=1, keepdims=True)
    return arc + d / np.maximum(n, 1e-6) * np.minimum(inset_mm, n)


def _smooth_runs(zs: np.ndarray, arcs: list, trim_mm: float = 10.0, median_w: int = 5,
                 mean_w: int = 7, min_run: int = 4) -> list:
    """Each slice's arc is fitted on its own, so neighbours jump (ridges, rings) and the ragged scan
    ends flare out. Smooth every arc point along the arm (a median to drop outliers, then a moving
    average over ~14 mm), drop the first and last ``trim_mm`` and runs too short to be an arm."""
    from scipy.ndimage import median_filter, uniform_filter1d

    out = list(arcs)
    z_lo, z_hi = zs.min() + trim_mm, zs.max() - trim_mm
    for i, z in enumerate(zs):
        if out[i] is not None and not (z_lo <= z <= z_hi):
            out[i] = None
    i = 0
    while i < len(out):
        if out[i] is None:
            i += 1
            continue
        j = i
        while j < len(out) and out[j] is not None:
            j += 1
        if j - i < min_run:
            for k in range(i, j):
                out[k] = None
        else:
            A = np.stack(out[i:j])  # (slices, n_arc, 2)
            if j - i >= median_w:
                A = median_filter(A, size=(median_w, 1, 1), mode="nearest")
            A = uniform_filter1d(A, size=min(mean_w, j - i), axis=0, mode="nearest")
            for k in range(i, j):
                out[k] = _tuck(A[k - i])
        i = j
    return out


def hand_floor(V: np.ndarray, table_y: float, hand_z: float = 5.0, cell: float = 2.0,
               lift: float = 0.3) -> tuple[np.ndarray, np.ndarray]:
    """The hand lies flat on the table, so its hidden underside is the table itself: a flat base at
    table height under the hand's footprint (hand and thumb), seen from below as a closed palm."""
    from scipy.ndimage import binary_closing, binary_fill_holes

    H = V[V[:, 2] < hand_z]
    if len(H) < 20 or np.percentile(H[:, 1], 2) - table_y > 10.0:
        # no hand, or it does not rest on the table (propped up: its palm side was scanned for real)
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64)
    x0, z0 = H[:, 0].min() - cell, H[:, 2].min() - cell
    nx = int(np.ceil((H[:, 0].max() - x0) / cell)) + 2
    nz = int(np.ceil((hand_z - z0) / cell)) + 2
    occ = np.zeros((nx, nz), bool)
    occ[((H[:, 0] - x0) / cell).astype(int), ((H[:, 2] - z0) / cell).astype(int)] = True
    occ = binary_fill_holes(binary_closing(occ, iterations=2))
    # pull the base 4 mm inside the hand's outline, so its square edge stays hidden under the scan
    from scipy.ndimage import binary_erosion

    occ = binary_erosion(occ, iterations=2)
    ii, jj = np.nonzero(occ)
    if not len(ii):
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64)
    corner = -np.ones((nx + 1, nz + 1), np.int64)
    verts = []

    def vid(i: int, j: int) -> int:
        if corner[i, j] < 0:
            corner[i, j] = len(verts)
            verts.append((x0 + i * cell, table_y + lift, z0 + j * cell))
        return int(corner[i, j])

    faces = []
    for i, j in zip(ii, jj):
        a, b, c, d = vid(i, j), vid(i + 1, j), vid(i + 1, j + 1), vid(i, j + 1)
        faces += [(a, b, c), (a, c, d)]  # normals face down (-y): the outside of a base
    return np.array(verts, float), np.array(faces, np.int64)


def arm_parts(skin: trimesh.Trimesh, table_y: float) -> ArmParts:
    Vs, Fs = np.asarray(skin.vertices, float), np.asarray(skin.faces, np.int64)
    Vp, Fp, centres = estimate_underside(skin, table_y)
    Vf, Ff = hand_floor(Vs, table_y)
    if len(Ff):
        Fp = np.vstack([Fp, Ff + len(Vp)]) if len(Fp) else Ff
        Vp = np.vstack([Vp, Vf]) if len(Vp) else Vf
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
