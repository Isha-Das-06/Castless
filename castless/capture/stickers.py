"""Neon stickers and washable-marker drawings found in the scan's colours.

Each skin vertex gets the mean colour of the RGB frames that see it (projected with K_rgb and the
OpenCV pose, depth-tested against the depth frame). Stickers: saturated (S > 0.55) green, magenta
or blue only (robust against skin tones), clustered on the mesh, one centre + normal per cluster.
Marker: dark, unsaturated vertices, rasterised in (z, s) arm space and skeletonised into stroke
polylines that the vent generator can follow.
"""
from __future__ import annotations

import numpy as np
import trimesh

from castless.core.scanio import ScanReader, arkit_to_cv

HUES = {"green": (90.0, 160.0), "blue": (200.0, 250.0), "magenta": (285.0, 335.0)}
DESIGN_FOR_COLOR = {"green": "circle", "magenta": "heart", "blue": "star"}


def rgb_to_hsv(c: np.ndarray) -> np.ndarray:
    """(N,3) in 0..1 -> (N,3) hue degrees, saturation, value."""
    r, g, b = c[:, 0], c[:, 1], c[:, 2]
    mx, mn = c.max(1), c.min(1)
    d = mx - mn
    h = np.zeros(len(c))
    m = d > 1e-9
    rm = m & (mx == r)
    gm = m & (mx == g) & ~rm
    bm = m & ~rm & ~gm
    h[rm] = (60 * ((g[rm] - b[rm]) / d[rm])) % 360
    h[gm] = 60 * ((b[gm] - r[gm]) / d[gm]) + 120
    h[bm] = 60 * ((r[bm] - g[bm]) / d[bm]) + 240
    s = np.where(mx > 1e-9, d / np.maximum(mx, 1e-9), 0)
    return np.column_stack([h, s, mx])


def skin_vertex_colors(reader: ScanReader, V_world_mm: np.ndarray, n_frames: int = 16,
                       depth_tol_mm: float = 6.0) -> np.ndarray:
    """Mean RGB (0..1) per vertex over frames that see it; NaN where no frame does."""
    K = reader.K_rgb
    Kd = reader.K_depth
    w, h = reader.meta.rgb_wh
    acc = np.zeros((len(V_world_mm), 3))
    cnt = np.zeros(len(V_world_mm))
    P = np.asarray(V_world_mm, float) / 1000.0
    for i in np.linspace(0, len(reader) - 1, min(n_frames, len(reader))).astype(int):
        f = reader.frame(int(i))
        if f.rgb is None or f.depth_mm is None:
            continue
        T = arkit_to_cv(f.T_wc)
        Pc = (P - T[:3, 3]) @ T[:3, :3]
        z = Pc[:, 2]
        ok = z > 0.05
        u = np.full(len(P), -1.0)
        v = np.full(len(P), -1.0)
        u[ok] = K[0, 0] * Pc[ok, 0] / z[ok] + K[0, 2]
        v[ok] = K[1, 1] * Pc[ok, 1] / z[ok] + K[1, 2]
        ok &= (u >= 0) & (u <= w - 1) & (v >= 0) & (v <= h - 1)
        # depth test in the depth image
        ud = np.round(Kd[0, 0] * Pc[:, 0] / np.maximum(z, 1e-6) + Kd[0, 2]).astype(int)
        vd = np.round(Kd[1, 1] * Pc[:, 1] / np.maximum(z, 1e-6) + Kd[1, 2]).astype(int)
        dh, dw = f.depth_mm.shape
        ok &= (ud >= 0) & (ud < dw) & (vd >= 0) & (vd < dh)
        idx = np.flatnonzero(ok)
        dz = f.depth_mm[vd[idx], ud[idx]].astype(float)
        vis = (dz > 0) & (np.abs(dz - z[idx] * 1000) < depth_tol_mm)
        idx = idx[vis]
        col = f.rgb[np.round(v[idx]).astype(int), np.round(u[idx]).astype(int)] / 255.0
        acc[idx] += col
        cnt[idx] += 1
    out = np.full((len(P), 3), np.nan)
    seen = cnt > 0
    out[seen] = acc[seen] / cnt[seen, None]
    return out


def _components(mesh: trimesh.Trimesh, mask: np.ndarray) -> list[np.ndarray]:
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    e = mesh.edges_unique
    keep = mask[e[:, 0]] & mask[e[:, 1]]
    e = e[keep]
    n = len(mesh.vertices)
    g = coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(n, n))
    _, lab = connected_components(g, directed=False)
    out = []
    for L in np.unique(lab[mask]):
        out.append(np.flatnonzero(mask & (lab == L)))
    return out


def detect_stickers(mesh: trimesh.Trimesh, colors: np.ndarray, min_sat: float = 0.55, min_val: float = 0.25,
                    min_area_mm2: float = 25.0) -> list[dict]:
    """Clusters of saturated green / magenta / blue vertices: [{color, design, pos_mm, normal, area_mm2}]."""
    hsv = rgb_to_hsv(np.nan_to_num(colors, nan=0.0))
    seen = np.isfinite(colors).all(1)
    area_v = np.zeros(len(mesh.vertices))
    np.add.at(area_v, mesh.faces.ravel(), np.repeat(mesh.area_faces / 3, 3))
    out = []
    for name, (h0, h1) in HUES.items():
        m = seen & (hsv[:, 1] > min_sat) & (hsv[:, 2] > min_val) & (hsv[:, 0] >= h0) & (hsv[:, 0] <= h1)
        if m.sum() < 5:
            continue
        for comp in _components(mesh, m):
            a = area_v[comp].sum()
            if a < min_area_mm2:
                continue
            w = area_v[comp] / a
            c = (mesh.vertices[comp] * w[:, None]).sum(0)
            n = (mesh.vertex_normals[comp] * w[:, None]).sum(0)
            n /= max(np.linalg.norm(n), 1e-9)
            out.append({"color": name, "design": DESIGN_FOR_COLOR[name], "pos_mm": c, "normal": n, "area_mm2": a})
    return out


def detect_marker_strokes(skin_arm: trimesh.Trimesh, colors: np.ndarray, prof, res: float = 0.5,
                          max_val: float = 0.3, max_sat: float = 0.45, min_len_mm: float = 15.0) -> list[np.ndarray]:
    """Dark marker lines -> skeleton polylines in (z, s) mm."""
    from scipy.ndimage import binary_dilation
    from skimage.morphology import disk, skeletonize

    hsv = rgb_to_hsv(np.nan_to_num(colors, nan=1.0))
    seen = np.isfinite(colors).all(1)
    dark = seen & (hsv[:, 2] < max_val) & (hsv[:, 1] < max_sat)
    if dark.sum() < 10:
        return []
    # Pen lines are thin: a quarter of the arm "dark" is a sleeve or a shadow, not a drawing (a real
    # rescan in a grey sweater spent 43 s tracing its knit as strokes).
    if dark.sum() > 0.25 * max(int(seen.sum()), 1):
        return []
    V = np.asarray(skin_arm.vertices)[dark]
    z = V[:, 2]
    th = np.arctan2(V[:, 0] - prof.at(z, "cx"), V[:, 1] - prof.at(z, "cy"))
    s = th * prof.at(z, "R")
    z0, s0 = z.min() - 3, s.min() - 3
    nz, ns = int((z.max() + 3 - z0) / res) + 1, int((s.max() + 3 - s0) / res) + 1
    img = np.zeros((nz, ns), bool)
    img[((z - z0) / res).astype(int), ((s - s0) / res).astype(int)] = True
    img = binary_dilation(img, structure=disk(3))
    skel = skeletonize(img)
    pts = np.argwhere(skel)
    if len(pts) == 0:
        return []
    # walk connected skeleton pixels into ordered polylines
    from scipy.spatial import cKDTree

    tree = cKDTree(pts)
    unused = np.ones(len(pts), bool)
    strokes = []
    deg = np.array([len(tree.query_ball_point(p, 1.5)) - 1 for p in pts])
    order = np.argsort(deg)  # start from endpoints
    for start in order:
        if not unused[start]:
            continue
        path = [start]
        unused[start] = False
        cur = start
        while True:
            nb = [j for j in tree.query_ball_point(pts[cur], 1.5) if unused[j]]
            if not nb:
                break
            cur = min(nb, key=lambda j: np.linalg.norm(pts[j] - pts[cur]))
            unused[cur] = False
            path.append(cur)
        poly = pts[path] * res + [z0, s0]
        if len(poly) > 1:
            strokes.append(poly)
    strokes = merge_strokes(strokes)
    length = lambda s: np.linalg.norm(np.diff(s, axis=0), axis=1).sum()  # noqa: E731
    return [s[:: max(1, len(s) // 200)] for s in strokes if length(s) >= min_len_mm]


def merge_strokes(strokes: list[np.ndarray], gap_mm: float = 4.0) -> list[np.ndarray]:
    """Join polylines whose ends meet (a skeleton walk stops at small spurs)."""
    strokes = [s for s in strokes if len(s) > 1]
    merged = True
    while merged and len(strokes) > 1:
        merged = False
        best = None
        for i in range(len(strokes)):
            for j in range(i + 1, len(strokes)):
                a, b = strokes[i], strokes[j]
                for ra in (False, True):
                    for rb in (False, True):
                        ea = a[0] if ra else a[-1]
                        sb = b[-1] if rb else b[0]
                        d = np.linalg.norm(ea - sb)
                        if d < gap_mm and (best is None or d < best[0]):
                            best = (d, i, j, ra, rb)
        if best:
            _, i, j, ra, rb = best
            a = strokes[i][::-1] if ra else strokes[i]
            b = strokes[j][::-1] if rb else strokes[j]
            strokes = [s for k, s in enumerate(strokes) if k not in (i, j)] + [np.vstack([a, b])]
            merged = True
    return strokes
