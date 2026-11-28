"""Printability checks -> ValidationReport (plan section 5.2)."""
from __future__ import annotations

import numpy as np
import trimesh

from castless.core.types import Check, ValidationReport


def wall_thickness_samples(mesh: trimesh.Trimesh, n: int = 4000, seed: int = 0, radial=None) -> np.ndarray:
    """Cast a ray inward from sampled surface points; the hit distance is the local wall.

    ``radial(P) -> unit vectors`` (from the arm axis) restricts samples to the inner/outer skins of
    the shell; without it, faces of vent and slot walls would measure strut widths instead."""
    import open3d as o3d

    if mesh.is_empty:
        return np.zeros(0)
    rng = np.random.default_rng(seed)
    fi = rng.choice(len(mesh.faces), min(n, len(mesh.faces)), replace=False, p=mesh.area_faces / mesh.area)
    tri = mesh.triangles[fi]
    w = rng.dirichlet([1, 1, 1], len(fi))
    P = np.einsum("ij,ijk->ik", w, tri)
    N = mesh.face_normals[fi]
    if radial is not None:
        keep = np.abs(np.einsum("ij,ij->i", N, radial(P))) > 0.7
        P, N = P[keep], N[keep]
    sc = o3d.t.geometry.RaycastingScene()
    sc.add_triangles(o3d.core.Tensor(mesh.vertices.astype(np.float32)), o3d.core.Tensor(mesh.faces.astype(np.uint32)))
    rays = np.hstack([P - N * 1e-3, -N]).astype(np.float32)
    ans = sc.cast_rays(o3d.core.Tensor(rays))
    t = ans["t_hit"].numpy()
    n_hit = ans["primitive_normals"].numpy()
    # only rays that cross the wall to its opposite face; rays near a cut rim leave through the rim
    opposite = np.einsum("ij,ij->i", n_hit, N) < -0.7
    return t[np.isfinite(t) & opposite]


def n_components(mesh: trimesh.Trimesh) -> int:
    """Connected components over shared vertices (much faster than ``mesh.split``)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    if mesh.is_empty:
        return 0
    e = mesh.edges_unique
    n = len(mesh.vertices)
    g = coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(n, n))
    k, lab = connected_components(g, directed=False)
    used = np.unique(mesh.faces)
    return int(len(np.unique(lab[used])))


def is_manifold(mesh: trimesh.Trimesh) -> bool:
    try:
        import manifold3d as m3d

        mf = m3d.Manifold(m3d.Mesh(vert_properties=np.asarray(mesh.vertices, np.float32),
                                   tri_verts=np.asarray(mesh.faces, np.uint32)))
        return mf.status() == m3d.Error.NoError and mf.num_tri() > 0
    except Exception:
        return False


def repair(mesh: trimesh.Trimesh) -> tuple[trimesh.Trimesh, list[str]]:
    done = []
    m = mesh.copy()
    parts = m.split(only_watertight=False)
    if len(parts) > 1:
        m = max(parts, key=lambda q: q.area)
        done.append(f"kept largest of {len(parts)} parts")
    if not m.is_watertight:
        trimesh.repair.fill_holes(m)
        done.append("filled holes")
    if not m.is_watertight:
        import pymeshfix

        v, f = pymeshfix.clean_from_arrays(m.vertices, m.faces)
        m = trimesh.Trimesh(v, f, process=True)
        done.append("pymeshfix")
    if m.volume < 0:
        m.invert()
    return m, done


def validate(mesh: trimesh.Trimesh, thickness_mm: float, islands_removed: int = 0,
             min_wall_floor: float = 1.5, try_repair: bool = True, wall_samples: int = 4000,
             radial=None) -> tuple[trimesh.Trimesh, ValidationReport]:
    repaired: list[str] = []
    m = mesh
    if try_repair and (not m.is_watertight or n_components(m) > 1):
        m, repaired = repair(m)
    watertight = bool(m.is_watertight)
    manifold = is_manifold(m)
    walls = wall_thickness_samples(m, n=wall_samples, radial=radial)
    # knife edges where a cut (thumb capsule, vents) meets the wall obliquely give a few short rays;
    # the 5th percentile is the wall, thin_area_pct reports how much is thin
    min_wall = float(np.percentile(walls, 5)) if len(walls) else 0.0
    median_wall = float(np.median(walls)) if len(walls) else 0.0
    thin = float((walls < 0.8 * thickness_mm).mean() * 100) if len(walls) else 100.0
    down = m.face_normals[:, 1] < -np.cos(np.radians(45))  # printed dorsal side up, -y is down
    overhang = float(m.area_faces[down].sum() / 100.0)
    one_part = n_components(m) == 1
    checks = [
        Check(name="watertight", **{"pass": watertight}, value=float(watertight)),
        Check(name="manifold", **{"pass": manifold}, value=float(manifold)),
        Check(name="one_part", **{"pass": one_part}, value=float(one_part)),
        Check(name="min_wall_mm", **{"pass": min_wall >= min_wall_floor}, value=round(min_wall, 3)),
        Check(name="thin_area_pct", **{"pass": thin < 10.0}, value=round(thin, 2)),
    ]
    ok = all(c.pass_ for c in checks)
    rep = ValidationReport(watertight=watertight, manifold=manifold, islands_removed=islands_removed,
                           min_wall_mm=round(min_wall, 3), median_wall_mm=round(median_wall, 3), thin_area_pct=round(thin, 2),
                           overhang_cm2=round(overhang, 2), repaired=repaired, **{"pass": ok}, checks=checks)
    return m, rep
