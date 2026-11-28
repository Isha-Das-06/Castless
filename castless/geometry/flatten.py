"""Flat pattern of the splint's inner surface (plan section 9, "flat pattern").

1. Sample the skin on a (z, theta) grid by casting rays out from the arm axis, push each hit out
   along its normal by the gap: that is the splint's inner surface.
2. Keep the grid cells inside the trim (arc, MCP plane, proximal end), outside the thumb cut-out and
   strap slots; triangulate; largest component.
3. LSCM (libigl) pinned at two far boundary vertices, rescaled to the true area, then ARAP refine.
   If libigl misbehaves, a scipy LSCM fallback is used, and finally the raw (z, s) unwrap.
4. Per-face area distortion (warn when p95 > 3 %), boundary loops become the outlines.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import trimesh

from castless.core.types import DesignParams


@dataclass
class FlatPattern:
    V: np.ndarray  # (n,3) inner surface, ArmFrame mm
    F: np.ndarray
    uv: np.ndarray  # (n,2) mm
    distortion: np.ndarray  # per face, area ratio - 1
    outlines: list[np.ndarray]  # closed polylines in uv mm (first = outer)
    method: str

    @property
    def p95_pct(self) -> float:
        return float(np.percentile(np.abs(self.distortion), 95) * 100) if len(self.distortion) else 0.0

    @property
    def extents(self) -> tuple[np.ndarray, np.ndarray]:
        pts = np.vstack(self.outlines) if self.outlines else self.uv
        return pts.min(0), pts.max(0)


# ------------------------------------------------------------------ parameterisation


def _far_pair(V: np.ndarray, F: np.ndarray) -> np.ndarray:
    import igl

    loop = np.asarray(igl.boundary_loop(F.astype(np.int64)))
    if len(loop) < 2:
        loop = np.arange(len(V))
    P = V[loop]
    i = int(np.argmax(np.linalg.norm(P - P[0], axis=1)))
    j = int(np.argmax(np.linalg.norm(P - P[i], axis=1)))
    return np.array([loop[i], loop[j]])


def _rescale(V: np.ndarray, F: np.ndarray, uv: np.ndarray) -> np.ndarray:
    a3 = trimesh.triangles.area(V[F]).sum()
    uv3 = np.column_stack([uv, np.zeros(len(uv))])
    a2 = trimesh.triangles.area(uv3[F]).sum()
    uv = uv * np.sqrt(a3 / max(a2, 1e-12))
    return uv - uv.mean(0)


def lscm_scipy(V: np.ndarray, F: np.ndarray, pin: np.ndarray) -> np.ndarray:
    """Fallback LSCM: minimise the conformal energy with two pinned vertices (sparse least squares)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.linalg import lsqr

    n = len(V)
    rows, cols, vals = [], [], []
    r = 0
    for f in F:
        p0, p1, p2 = V[f]
        e1, e2 = p1 - p0, p2 - p0
        x = e1 / np.linalg.norm(e1)
        nrm = np.cross(e1, e2)
        area2 = np.linalg.norm(nrm)
        if area2 < 1e-12:
            continue
        y = np.cross(nrm / area2, x)
        q = np.array([[0, 0], [e1 @ x, e1 @ y], [e2 @ x, e2 @ y]])
        # W_j = (x_{j+2}-x_{j+1}) + i (y_{j+2}-y_{j+1}) for local coords
        W = [(q[(j + 2) % 3] - q[(j + 1) % 3]) for j in range(3)]
        s = 1 / np.sqrt(area2)
        for j in range(3):
            wr, wi = W[j]
            # real part: sum wr*u - wi*v ; imag: sum wi*u + wr*v
            rows += [r, r, r + 1, r + 1]
            cols += [f[j], n + f[j], f[j], n + f[j]]
            vals += [wr * s, -wi * s, wi * s, wr * s]
        r += 2
    A = coo_matrix((vals, (rows, cols)), shape=(r, 2 * n)).tocsc()
    free = np.ones(2 * n, bool)
    pinned_vals = {pin[0]: (0.0, 0.0), pin[1]: (np.linalg.norm(V[pin[1]] - V[pin[0]]), 0.0)}
    b = np.zeros(r)
    for i, (u, v) in pinned_vals.items():
        b -= A[:, i].toarray().ravel() * u + A[:, n + i].toarray().ravel() * v
        free[i] = free[n + i] = False
    x = lsqr(A[:, free], b, atol=1e-10, btol=1e-10, iter_lim=20000)[0]
    full = np.zeros(2 * n)
    full[free] = x
    for i, (u, v) in pinned_vals.items():
        full[i], full[n + i] = u, v
    return np.column_stack([full[:n], full[n:]])


def parameterize(V: np.ndarray, F: np.ndarray, arap: bool = True) -> tuple[np.ndarray, str]:
    pin = _far_pair(V, F)
    bc = np.array([[0.0, 0.0], [np.linalg.norm(V[pin[1]] - V[pin[0]]), 0.0]])
    method = "lscm"
    try:
        import igl

        ok, uv = igl.lscm(V.astype(np.float64), F.astype(np.int64), pin.astype(np.int64), bc)
        uv = np.asarray(uv, float)
        if not ok or not np.isfinite(uv).all() or np.ptp(uv, axis=0).min() < 1e-6:
            raise RuntimeError("igl.lscm failed")
    except Exception:
        uv = lscm_scipy(V, F, pin)
        method = "lscm-scipy"
    uv = _rescale(V, F, uv)
    if arap:
        # ARAP refine (pinned at the same two vertices); kept only if it is sane and better
        try:
            import igl

            solver = igl.ARAP(V.astype(np.float64), F.astype(np.int64), 2, pin.astype(np.int64))
            uv2 = np.asarray(solver.solve(uv[pin], uv), float)
            if _sane(V, F, uv2) and _p95(V, F, uv2) <= _p95(V, F, uv):
                uv, method = uv2 - uv2.mean(0), method + "+arap"
        except Exception:
            pass
    return uv, method


def _sane(V, F, uv) -> bool:
    if not np.isfinite(uv).all():
        return False
    ext3 = np.ptp(V, axis=0).max()
    return np.ptp(uv, axis=0).min() > 0.05 * ext3


def _p95(V, F, uv) -> float:
    return float(np.percentile(np.abs(area_distortion(V, F, uv)), 95))


def area_distortion(V: np.ndarray, F: np.ndarray, uv: np.ndarray) -> np.ndarray:
    a3 = trimesh.triangles.area(V[F])
    uv3 = np.column_stack([uv, np.zeros(len(uv))])
    a2 = trimesh.triangles.area(uv3[F])
    ok = a3 > 1e-9
    out = np.zeros(len(F))
    out[ok] = a2[ok] / a3[ok] - 1.0
    return out


def boundary_outlines(F: np.ndarray, uv: np.ndarray) -> list[np.ndarray]:
    import igl

    loops = igl.all_boundary_loop(F.astype(np.int64))
    out = [uv[np.asarray(lp)] for lp in loops if len(lp) >= 3]

    def area(p):
        x, y = p[:, 0], p[:, 1]
        return 0.5 * abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1)))

    return sorted(out, key=area, reverse=True)


def flatten_mesh(V: np.ndarray, F: np.ndarray, arap: bool = True):
    """(uv, distortion, outlines, method) for an open disc-like surface mesh."""
    uv, method = parameterize(V, F, arap)
    return uv, area_distortion(V, F, uv), boundary_outlines(F, uv), method


# ------------------------------------------------------------------ splint inner surface


def inner_surface(ctx, p: DesignParams, step_mm: float = 2.0) -> trimesh.Trimesh:
    import open3d as o3d

    from castless.geometry.shell import mcp_plane, slot_centres

    prof = ctx.prof
    lm = ctx.lm
    p0, n = mcp_plane(lm, p.distal.plane_offset_mm)
    z_lo = float(max(prof.z.min() + 2, p0[2] - 40))
    z_hi = float(min(p.proximal_len_mm, prof.z.max() - 2))
    R_mean = float(np.mean(prof.at(np.linspace(z_lo, z_hi, 50), "R")))
    half = np.radians(p.arc_deg) / 2
    zs = np.arange(z_lo, z_hi + 1e-6, step_mm)
    ths = np.arange(-half, half + 1e-9, step_mm / R_mean)
    Z, TH = np.meshgrid(zs, ths, indexing="ij")
    cx, cy = prof.at(Z, "cx"), prof.at(Z, "cy")
    org = np.stack([cx, cy, Z], -1).reshape(-1, 3)
    dirs = np.stack([np.sin(TH), np.cos(TH), np.zeros_like(TH)], -1).reshape(-1, 3)
    sc = o3d.t.geometry.RaycastingScene()
    sc.add_triangles(o3d.core.Tensor(np.asarray(ctx.skin_arm.vertices, np.float32)),
                     o3d.core.Tensor(np.asarray(ctx.skin_arm.faces, np.uint32)))
    ans = sc.cast_rays(o3d.core.Tensor(np.hstack([org, dirs]).astype(np.float32)))
    t = ans["t_hit"].numpy()
    nrm = ans["primitive_normals"].numpy()
    hit = np.isfinite(t)
    nrm = np.where((np.einsum("ij,ij->i", nrm, dirs) < 0)[:, None], -nrm, nrm)  # outward
    P = org + dirs * np.where(hit, t, 0)[:, None] + nrm * p.gap_mm
    keep = hit.copy()
    keep &= ((P - p0) @ n) <= 0  # proximal of the MCP plane
    if p.thumb.mode == "cutout":
        a, b = lm["thumb_cmc"], lm["thumb_ip"]
        ab = b - a
        tt = np.clip(((P - a) @ ab) / (ab @ ab), 0, 1)
        dist = np.linalg.norm(P - (a + tt[:, None] * ab), axis=1)
        keep &= dist > ctx.thumb_r + p.thumb.clearance_mm
    if p.straps.count > 0:
        s = TH.reshape(-1) * prof.at(Z.reshape(-1), "R")
        s_edge = half * prof.at(Z.reshape(-1), "R") - 7.0 - p.straps.slot_w_mm / 2
        for zc in slot_centres(p, float(p0[2]), p.proximal_len_mm):
            inz = np.abs(Z.reshape(-1) - zc) < p.straps.slot_len_mm / 2
            for sgn in (-1, 1):
                keep &= ~(inz & (np.abs(s - sgn * s_edge) < p.straps.slot_w_mm / 2))
    nz, nt = Z.shape
    idx = np.arange(nz * nt).reshape(nz, nt)
    k = keep.reshape(nz, nt)
    a, b_, c, d = idx[:-1, :-1], idx[1:, :-1], idx[1:, 1:], idx[:-1, 1:]
    q = k[:-1, :-1] & k[1:, :-1] & k[1:, 1:] & k[:-1, 1:]
    F = np.vstack([np.stack([a[q], b_[q], c[q]], -1), np.stack([a[q], c[q], d[q]], -1)])
    m = trimesh.Trimesh(P, F, process=True)
    m.update_faces(m.nondegenerate_faces())
    m.remove_unreferenced_vertices()
    parts = m.split(only_watertight=False)
    if len(parts) > 1:
        m = max(parts, key=lambda x: x.area)
    return m


def flat_pattern(ctx, p: DesignParams) -> FlatPattern:
    m = inner_surface(ctx, p)
    V, F = np.asarray(m.vertices), np.asarray(m.faces)
    try:
        uv, dist, outlines, method = flatten_mesh(V, F)
    except Exception:
        # last resort (plan cut): raw (z, s) unwrap
        prof = ctx.prof
        th = np.arctan2(V[:, 0] - prof.at(V[:, 2], "cx"), V[:, 1] - prof.at(V[:, 2], "cy"))
        uv = np.column_stack([th * prof.at(V[:, 2], "R"), V[:, 2]])
        dist, outlines, method = area_distortion(V, F, uv), boundary_outlines(F, uv), "zs-unwrap"
    # orient: the forearm axis (ArmFrame z) runs up the page, proximal at the top
    g = np.linalg.lstsq(np.column_stack([uv, np.ones(len(uv))]), V[:, 2], rcond=None)[0][:2]
    ang = np.arctan2(g[0], g[1])
    c, s = np.cos(ang), np.sin(ang)
    Rm = np.array([[c, -s], [s, c]])
    uv = uv @ Rm.T
    outlines = [o @ Rm.T for o in outlines]
    lo = np.vstack(outlines).min(0) if outlines else uv.min(0)
    uv = uv - lo
    outlines = [o - lo for o in outlines]
    return FlatPattern(V, F, uv, dist, outlines, method)
