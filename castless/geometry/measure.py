"""Swelling measurement: slab volume, circumference profile, radial change, old-splint clearance.

Each cross-section z (ArmFrame) is cut from the skin. The scan never sees the volar side resting on
the table (decision 1.1), so an open section is completed with an axis-aligned ellipse fitted to
the visible part and clipped at the table; a closed section (arm propped on foam blocks) is used
as is. Area integrates to volume (Simpson), the outline length gives the circumference.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import trimesh
from shapely.geometry import Polygon

from castless.core import xform


def fit_ellipse_axis_aligned(P: np.ndarray):
    """Least squares A x^2 + B y^2 + C x + D y = 1. Returns (cx, cy, a, b) or None."""
    x, y = P[:, 0], P[:, 1]
    M = np.column_stack([x * x, y * y, x, y])
    try:
        A, B, C, D = np.linalg.lstsq(M, np.ones(len(P)), rcond=None)[0]
    except np.linalg.LinAlgError:
        return None
    if A <= 0 or B <= 0:
        return None
    cx, cy = -C / (2 * A), -D / (2 * B)
    k = 1 + A * cx * cx + B * cy * cy
    if k <= 0:
        return None
    return cx, cy, np.sqrt(k / A), np.sqrt(k / B)


def _longest_loop(mesh: trimesh.Trimesh, z: float) -> tuple[np.ndarray, bool] | None:
    sec = mesh.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1])
    if sec is None:
        return None
    best, closed = None, False
    for ent in sec.entities:
        pts = sec.vertices[ent.points][:, :2]
        if best is None or len(pts) > len(best):
            best, closed = pts, bool(ent.closed)
    return (best, closed) if best is not None and len(best) >= 6 else None


def completion_arc(pts: np.ndarray, table_y: float, n_arc: int = 64, forearm: bool = True) -> np.ndarray | None:
    """The hidden part of an open section: an ellipse arc from the loop's end back to its start,
    passing under the arm and clipped at the table. ``n_arc`` points, both loop ends included.

    ``forearm``: when only the top cap was scanned, a free ellipse fit to the cap is ill-conditioned;
    use the table contact and typical forearm proportions instead (``armshape``)."""
    from castless.geometry.armshape import section_ellipse, sides_seen

    if forearm and not sides_seen(pts[:, 1], table_y):
        el = section_ellipse(pts[:, 0], pts[:, 1], table_y)[:4]
    else:
        el = fit_ellipse_axis_aligned(pts)
    if el is None:
        return None
    cx, cy, a, b = el
    p0, p1 = pts[0], pts[-1]
    t0 = np.arctan2((p0[1] - cy) / b, (p0[0] - cx) / a)
    t1 = np.arctan2((p1[1] - cy) / b, (p1[0] - cx) / a)
    # go from the end of the loop back to its start the way that passes under the arm (theta = -pi/2)
    sweep = (t0 - t1) % (2 * np.pi)
    mid = t1 + sweep / 2
    if np.sin(mid) > 0:  # that way passes over the top: go the other way round
        sweep -= 2 * np.pi
    ts = t1 + np.linspace(0, sweep, n_arc)
    return np.column_stack([cx + a * np.cos(ts), np.maximum(cy + b * np.sin(ts), table_y)])


def complete_section(pts: np.ndarray, closed: bool, table_y: float, n_arc: int = 64) -> Polygon | None:
    if closed:
        poly = Polygon(pts).buffer(0)
        return poly if poly.area > 0 else None
    arc = completion_arc(pts, table_y, n_arc)
    if arc is None:
        return None
    poly = Polygon(np.vstack([pts, arc[1:-1]])).buffer(0)
    if poly.geom_type == "MultiPolygon":
        poly = max(poly.geoms, key=lambda g: g.area)
    return poly if poly.area > 0 else None


@dataclass
class SlabProfile:
    z: np.ndarray
    area: np.ndarray  # mm^2 (nan where the slice failed)
    circ: np.ndarray  # mm

    def volume_ml(self) -> float:
        ok = np.isfinite(self.area)
        if ok.sum() < 3:
            return float("nan")
        z, a = self.z[ok], self.area[ok]
        from scipy.integrate import simpson

        return float(simpson(a, x=z) / 1000.0)


def slab_profile(skin_arm: trimesh.Trimesh, table_y: float, z0: float = 20.0, z1: float = 120.0,
                 dz: float = 1.0) -> SlabProfile:
    zs = np.arange(z0, z1 + dz / 2, dz)
    area = np.full(len(zs), np.nan)
    circ = np.full(len(zs), np.nan)
    for i, z in enumerate(zs):
        loop = _longest_loop(skin_arm, float(z))
        if loop is None:
            continue
        poly = complete_section(loop[0], loop[1], table_y)
        if poly is None:
            continue
        area[i], circ[i] = poly.area, poly.exterior.length
    return SlabProfile(zs, area, circ)


def slab_volume_ml(skin_arm: trimesh.Trimesh, table_y: float, z0: float = 20.0, z1: float = 120.0) -> float:
    return slab_profile(skin_arm, table_y, z0, z1).volume_ml()


@dataclass
class CompareResult:
    T_new_to_ref: np.ndarray
    rmse: float
    fitness: float
    vol_ref_ml: float
    vol_new_ml: float
    dist_mm: np.ndarray  # per new-skin vertex, signed distance to the ref skin (+ = bigger)
    V_new_in_ref: np.ndarray
    F_new: np.ndarray
    median_radial_mm: float
    mean_radial_mm: float
    max_mm: float
    circ_profile: list
    align_warning: bool
    offset_mm: float


def compare_skins(ref_skin: trimesh.Trimesh, ref_table_y: float, ref_lm: dict, new_skin: trimesh.Trimesh,
                  new_table_y: float, new_lm: dict, z0: float = 20.0, z1: float = 120.0,
                  T_init: np.ndarray | None = None) -> CompareResult:
    from castless.geometry.grid import signed_distance
    from castless.geometry.register import register

    reg = register(ref_skin, new_skin, ref_lm, new_lm, T_init=T_init)
    T = reg.T
    Vn = xform.apply(T, np.asarray(new_skin.vertices))
    new_in_ref = trimesh.Trimesh(Vn, new_skin.faces, process=False)
    table_new_in_ref = float(xform.apply(T, np.array([[0.0, new_table_y, 0.0]]))[0, 1])
    pr = slab_profile(ref_skin, ref_table_y, z0, z1)
    pn = slab_profile(new_in_ref, table_new_in_ref, z0, z1)
    dist = signed_distance(ref_skin, Vn)
    slab = (Vn[:, 2] >= z0) & (Vn[:, 2] <= z1)
    ds = dist[slab] if slab.any() else dist
    circ = [(float(z), float(a), float(b)) for z, a, b in zip(pr.z[::5], pr.circ[::5], pn.circ[::5])
            if np.isfinite(a) and np.isfinite(b)]
    return CompareResult(T, reg.rmse_mm, reg.fitness, pr.volume_ml(), pn.volume_ml(), dist.astype(np.float32),
                         Vn, np.asarray(new_skin.faces), float(np.median(ds)), float(np.mean(ds)),
                         float(np.percentile(np.abs(ds), 99)), circ, reg.warning, reg.offset_mm)


def splint_clearance(splint: trimesh.Trimesh, old_skin: trimesh.Trimesh, new_skin_in_ref: trimesh.Trimesh,
                     gap_mm: float, thickness_mm: float) -> tuple[np.ndarray, float]:
    """Per old-splint vertex: distance from its inner surface to the new skin (< 0 = digs in).

    Inner and outer vertices are told apart against the OLD skin (inner sit at the gap, outer a wall
    further out). Returns (clearance per vertex, interference % of inner-surface vertices)."""
    from castless.geometry.grid import signed_distance

    V = np.asarray(splint.vertices)
    outer = signed_distance(old_skin, V) > gap_mm + thickness_mm / 2
    d = signed_distance(new_skin_in_ref, V)
    clearance = np.where(outer, d - thickness_mm, d).astype(np.float32)
    inner = ~outer
    pct = float((clearance[inner] < 0).mean() * 100) if inner.any() else 0.0
    return clearance, pct
