"""Fused TSDF surface -> clean skin mesh (world mm), saved under derived/."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import trimesh

from castless.capture.fusion import Fusion, TablePlane, fuse_source


def refine_table(mesh: trimesh.Trimesh, table: TablePlane, band_mm: float = 15.0, max_tilt_deg: float = 10.0,
                 min_pts: int = 300) -> TablePlane:
    """Re-fit the table from the fused surface itself: the flat, upward-facing patches around the arm.

    The first estimate comes from a few raw depth frames, and real LiDAR leaves it a few millimetres
    off and slightly tilted (a real iPhone scan: ~5 mm low, so the tabletop survived the cut and was
    glued to the arm). The fused surface averages hundreds of frames, so fitting to it is far tighter.
    """
    V = np.asarray(mesh.vertices) / 1000.0
    N = np.asarray(mesh.vertex_normals)
    n, d = table.n.copy(), float(table.d)
    for band in (band_mm, band_mm / 2, band_mm / 4):
        h = (V @ n + d) * 1000.0
        sel = (np.abs(h) < band) & (N @ n > 0.95)
        if sel.sum() < min_pts:
            break
        P = V[sel]
        c = P.mean(axis=0)
        nn = np.linalg.svd(P - c, full_matrices=False)[2][2]
        if nn @ n < 0:
            nn = -nn
        if nn @ table.n < np.cos(np.radians(max_tilt_deg)):
            break  # drifting onto something else: keep the last good plane
        n, d = nn, float(-nn @ c)
    return TablePlane(n, d, table.inlier_frac)


def trim_slivers(m: trimesh.Trimesh, rounds: int = 3) -> None:
    """Strip one-triangle-wide strands from the scan's edges (they render as thin spikes): repeatedly
    drop faces with two or more boundary edges."""
    for _ in range(rounds):
        edges = np.sort(m.edges, axis=1)  # three per face, in face order
        uniq, inv, counts = np.unique(edges, axis=0, return_inverse=True, return_counts=True)
        boundary_per_face = (counts[inv] == 1).reshape(-1, 3).sum(axis=1)
        drop = boundary_per_face >= 2
        if not drop.any():
            break
        m.update_faces(~drop)
        m.remove_unreferenced_vertices()


def smooth_boundary(m: trimesh.Trimesh, iterations: int = 6, w: float = 0.5) -> None:
    """Even out the scan's ragged open edges (thin parts like the thumb, seen at low depth resolution,
    end in jagged fringes). Only boundary vertices move, each towards its two boundary neighbours."""
    from scipy.sparse import coo_matrix

    e = np.sort(m.edges, axis=1)
    uniq, counts = np.unique(e, axis=0, return_counts=True)
    b = uniq[counts == 1]
    if not len(b):
        return
    n = len(m.vertices)
    A = coo_matrix((np.ones(2 * len(b)), (np.r_[b[:, 0], b[:, 1]], np.r_[b[:, 1], b[:, 0]])), shape=(n, n)).tocsr()
    deg = np.asarray(A.sum(axis=1)).ravel()
    on = deg > 0
    V = np.asarray(m.vertices, float).copy()
    for _ in range(iterations):
        mean = (A @ V)[on] / deg[on, None]
        V[on] = (1 - w) * V[on] + w * mean
    m.vertices = V


def clean_skin(mesh: trimesh.Trimesh, table: TablePlane | None, clear_mm: float = 4.0,
               smooth_iters: int = 12) -> trimesh.Trimesh:
    if mesh.is_empty:
        return mesh
    m = mesh.copy()
    if table is not None:
        h = (m.vertices / 1000.0) @ table.n + table.d
        keep_v = h * 1000.0 >= clear_mm
        m.update_faces(keep_v[m.faces].all(axis=1))
        m.remove_unreferenced_vertices()
    parts = m.split(only_watertight=False)
    if len(parts) > 1:
        m = max(parts, key=lambda p: p.area)
    if smooth_iters:
        trim_slivers(m)
        trimesh.smoothing.filter_taubin(m, lamb=0.5, nu=-0.53, iterations=smooth_iters)
        smooth_boundary(m)
    m.fix_normals()
    return m


def save_skin(scan_folder: Path, skin: trimesh.Trimesh, table: TablePlane | None) -> None:
    d = Path(scan_folder) / "derived"
    d.mkdir(exist_ok=True)
    skin.export(d / "skin_world_mm.ply")
    if table is not None:
        (d / "table_plane.json").write_text(json.dumps(table.to_json(), indent=2))


def load_skin(scan_folder: Path) -> tuple[trimesh.Trimesh, TablePlane | None]:
    d = Path(scan_folder) / "derived"
    skin = trimesh.load(d / "skin_world_mm.ply", process=False)
    tp = d / "table_plane.json"
    table = TablePlane.from_json(json.loads(tp.read_text())) if tp.exists() else None
    return skin, table


def build_skin(scan_folder: Path, fusion: Fusion | None = None, on_frame=None, save: bool = True):
    """Fuse a recorded scan folder (replay) and return (skin_world_mm, table, fusion)."""
    from castless.capture.sources.replay import ReplaySource

    if fusion is None:
        src = ReplaySource(scan_folder, speed=0, load_rgb=False)
        fusion = fuse_source(src, on_frame=on_frame)
    raw = fusion.extract_mesh_mm()
    table = refine_table(raw, fusion.table) if fusion.table is not None and not raw.is_empty else fusion.table
    skin = clean_skin(raw, table)
    if save:
        save_skin(scan_folder, skin, table)
        st = fusion.stats
        (Path(scan_folder) / "derived/fusion_stats.json").write_text(json.dumps(
            {"seen": st.seen, "integrated": st.integrated, "rejected_empty": st.rejected_empty,
             "rejected_jump": st.rejected_jump}))
    return skin, table, fusion
