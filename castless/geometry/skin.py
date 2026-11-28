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


def level_table(mesh: trimesh.Trimesh, near: TablePlane | None = None, bin_mm: float = 2.0,
                band_mm: float = 6.0, max_tilt_deg: float = 5.0, min_pts: int = 500) -> TablePlane | None:
    """The table from the fused surface, using gravity: ARKit's world +y is up and a table is level,
    so the table is the biggest level layer (upward-facing points at one height), refined by a plane
    fit within a few millimetres of it and kept within ``max_tilt_deg`` of level.

    A real rescan locked RANSAC onto a plane 3 cm too low and 7 degrees tilted; the tabletop then
    measured 0-80 mm "above the table" and was kept as the arm. The level layer was obvious."""
    V = np.asarray(mesh.vertices, float)  # world mm
    if len(V) == 0:
        return None
    N = np.asarray(mesh.vertex_normals)
    lvl = N[:, 1] > 0.97
    if lvl.sum() < min_pts:
        return None
    y = V[lvl, 1]
    edges = np.arange(y.min(), y.max() + bin_mm, bin_mm)
    if len(edges) < 2:
        return None
    hist, edges = np.histogram(y, bins=edges)
    hist = np.convolve(hist, [1, 2, 1], mode="same")  # one layer can straddle two bins
    centres = edges[:-1] + bin_mm / 2
    pk = [i for i in range(len(hist)) if hist[i] >= 0.25 * hist.max()
          and (i == 0 or hist[i] >= hist[i - 1]) and (i == len(hist) - 1 or hist[i] >= hist[i + 1])]
    if near is not None and near.n[1] >= np.cos(np.radians(3.0)):
        # A level first estimate is trustworthy, and fusion already dropped the table pixels near it,
        # so the biggest level layer left is the top of the arm: keep the estimate (refine_table).
        return None
    # no estimate, or a tilted (wrong) one: the table is still in the mesh, as its biggest level layer
    y0 = float(centres[int(np.argmax(hist))])
    P = V[lvl & (np.abs(V[:, 1] - y0) < band_mm)] / 1000.0
    if len(P) < min_pts:
        return None
    c = P.mean(axis=0)
    n = np.linalg.svd(P - c, full_matrices=False)[2][2]
    if n[1] < 0:
        n = -n
    if n[1] < np.cos(np.radians(max_tilt_deg)):
        n = np.array([0.0, 1.0, 0.0])  # trust gravity over a tilted fit
    return TablePlane(n, float(-n @ c), near.inlier_frac if near is not None else 0.0)


def _local_table_height(P_mm: np.ndarray, table: TablePlane, table_pts: np.ndarray | None,
                        cell_mm: float = 20.0) -> np.ndarray:
    """Height of points above the table *under them*. Drift tilts a long recording's tabletop by
    several mm across the scene, so the table's own patches (``table_pts``) give a local height map;
    without them, the global plane."""
    h = ((P_mm / 1000.0) @ table.n + table.d) * 1000.0
    if table_pts is None or len(table_pts) < 200:
        return h
    from scipy.spatial import cKDTree

    ht = ((table_pts / 1000.0) @ table.n + table.d) * 1000.0
    key = np.floor(table_pts[:, [0, 2]] / cell_mm).astype(np.int64)
    uk, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.ravel()
    med = np.array([np.median(ht[inv == i]) for i in range(len(uk))])
    cnt = np.bincount(inv)
    ok = cnt >= 5
    if ok.sum() < 3:
        return h
    centres = (uk[ok] + 0.5) * cell_mm
    tree = cKDTree(centres)
    k = min(4, int(ok.sum()))
    _, idx = tree.query(P_mm[:, [0, 2]], k=k)
    local = np.median(med[ok][np.atleast_2d(idx).reshape(len(P_mm), -1)], axis=1)
    return h - local


def keep_arm_core(m: trimesh.Trimesh, table: TablePlane, low_mm: float = 10.0, rings: int = 12,
                  table_pts: np.ndarray | None = None) -> None:
    """Keep the arm and drop low leftovers that only touch it somewhere (a real rescan kept a strip of
    table edge joined at the elbow end; it pulled the wrist centre 6 cm sideways).

    The arm's core is the largest connected part higher than ``low_mm`` above the table. Low faces
    are then added back only where they border that core, ring by ring: the arm's lower sides come
    back along their whole length, a separate strip only within a few rings of where it touched."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    if len(m.faces) < 50:
        return
    h = _local_table_height(np.asarray(m.triangles_center), table, table_pts)
    high = h >= low_mm
    if high.sum() < 20 or high.all():
        return
    adj = m.face_adjacency
    nf = len(m.faces)
    hh = adj[high[adj[:, 0]] & high[adj[:, 1]]]
    g = coo_matrix((np.ones(len(hh)), (hh[:, 0], hh[:, 1])), shape=(nf, nf))
    _, lab = connected_components(g, directed=False)
    lab = np.where(high, lab, -1)
    counts = np.bincount(lab[high])
    keep = lab == int(np.argmax(counts))
    A = coo_matrix((np.ones(2 * len(adj)), (np.r_[adj[:, 0], adj[:, 1]], np.r_[adj[:, 1], adj[:, 0]])),
                   shape=(nf, nf)).tocsr()
    low = ~high
    for _ in range(rings):
        grow = low & ~keep & (A @ keep.astype(np.float64) > 0)
        if not grow.any():
            break
        keep |= grow
    if keep.all():
        return
    m.update_faces(keep)
    m.remove_unreferenced_vertices()


def clean_skin(mesh: trimesh.Trimesh, table: TablePlane | None, clear_mm: float = 4.0,
               smooth_iters: int = 12, table_band_mm: float = 12.0, drifted: bool = False,
               leftover_mm2: float = 12000.0) -> trimesh.Trimesh:
    if mesh.is_empty:
        return mesh
    m = mesh.copy()
    if table is not None:
        h = (m.vertices / 1000.0) @ table.n + table.d
        keep_v = h * 1000.0 >= clear_mm
        m.update_faces(keep_v[m.faces].all(axis=1))
        m.remove_unreferenced_vertices()
        # Long recordings drift: the tabletop then comes out a few mm off flat and survives a single
        # plane cut, glued to the arm. Flat, level patches lying low over the table are table, not arm
        # (the forearm's surface is higher and curved): drop them too.
        hf = ((m.triangles_center / 1000.0) @ table.n + table.d) * 1000.0
        flat = (m.face_normals @ table.n > 0.97) & (hf < table_band_mm)
        # Only a real leftover tabletop (a big flat patch) needs the aggressive clean-up; fingers resting
        # on the table are flat and low too, but small (the first real scan lost them otherwise).
        if drifted or float(m.area_faces[flat].sum()) > leftover_mm2:
            table_pts = m.triangles_center[flat].copy()  # where the (drifting) table actually is
            if flat.any():
                m.update_faces(~flat)
                m.remove_unreferenced_vertices()
            keep_arm_core(m, table, table_pts=table_pts)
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
    table = level_table(raw, fusion.table) if not raw.is_empty else None
    # The tilted-table case (a drifting recording) leaves tabletop in the mesh: only then use the
    # aggressive clean-up, which also trims low flat parts like fingers resting on the table.
    drifted = False  # decided in clean_skin from what is actually left of the table
    if table is None:
        table = refine_table(raw, fusion.table) if fusion.table is not None and not raw.is_empty else fusion.table
    skin = clean_skin(raw, table, drifted=drifted)
    if save:
        save_skin(scan_folder, skin, table)
        st = fusion.stats
        (Path(scan_folder) / "derived/fusion_stats.json").write_text(json.dumps(
            {"seen": st.seen, "integrated": st.integrated, "rejected_empty": st.rejected_empty,
             "rejected_jump": st.rejected_jump}))
    return skin, table, fusion
