"""Align a rescan to the reference scan (plan sections 9 and 12, "ICP absorbs the swelling").

Both skins are already in their own ArmFrame, whose +y is the table normal, so the residual
misalignment is a yaw about +y plus a translation. The prior comes from the landmarks (Kabsch,
projected to yaw-only). The refinement is point-to-plane ICP with Tukey weights that solves for one
extra unknown, a uniform normal offset ``s``. A swollen arm is roughly the old surface pushed out
along its normals; without ``s`` the rigid motion would soak that up (sliding along the taper or
dropping onto the dorsal surface). The rmse/fitness gate falls back to the landmark prior.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

from castless.core import xform


@dataclass
class Registration:
    T: np.ndarray  # new ArmFrame -> ref ArmFrame (mm)
    rmse_mm: float
    fitness: float
    offset_mm: float  # uniform normal offset absorbed by the solver (rough swelling estimate)
    used_icp: bool
    warning: bool


def kabsch_yaw(A: np.ndarray, B: np.ndarray) -> np.ndarray:
    """Rotation about +y only, plus a 3D translation, mapping rows of A onto B."""
    A, B = np.asarray(A, float), np.asarray(B, float)
    ca, cb = A.mean(0), B.mean(0)
    a, b = (A - ca)[:, [0, 2]], (B - cb)[:, [0, 2]]
    # angle maximising sum b . R a in the xz plane
    num = np.sum(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0])
    den = np.sum(a[:, 0] * b[:, 0] + a[:, 1] * b[:, 1])
    th = np.arctan2(-num, den)
    R = yaw(np.degrees(th))
    return xform.make(R, cb - R @ ca)


def yaw(deg: float) -> np.ndarray:
    c, s = np.cos(np.radians(deg)), np.sin(np.radians(deg))
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def _tukey(r: np.ndarray, k: float) -> np.ndarray:
    w = np.zeros_like(r)
    m = np.abs(r) < k
    w[m] = (1 - (r[m] / k) ** 2) ** 2
    return w


def icp_offset(src: np.ndarray, tgt: np.ndarray, tgt_n: np.ndarray, T0: np.ndarray,
               schedule=(20.0, 10.0, 5.0), iters: int = 12, k: float = 2.0, solve_offset: bool = True,
               prior_T: np.ndarray | None = None, prior_w: float = 0.0, regions: np.ndarray | None = None,
               fit_mask: np.ndarray | None = None):
    """Point-to-plane ICP, 4 rigid DOF (yaw, tx, ty, tz) + a normal offset per region.

    ``regions`` labels each source point (0..R-1) with its own offset: swelling (or a sleeve) is not
    uniform, the hand often stays as it was while the forearm grows, and one shared offset made a
    real sleeved rescan fail the fit (fitness 0.42) and fall back to the landmark-only prior.
    ``fit_mask`` picks the source points the final rmse / fitness are judged on (default: all).
    Returns (T, s, rmse, fitness) with ``s`` the offset of the last region (the forearm)."""
    tree = cKDTree(tgt)
    T = T0.copy()
    reg_id = np.zeros(len(src), int) if regions is None else np.asarray(regions, int)
    n_reg = int(reg_id.max()) + 1 if len(reg_id) else 1
    s = np.zeros(n_reg)
    n_par = 4 + (n_reg if solve_offset else 0)
    for max_corr in schedule:
        for _ in range(iters):
            P = xform.apply(T, src)
            d, j = tree.query(P, distance_upper_bound=max_corr + float(np.abs(s).max()))
            ok = np.isfinite(d)
            if ok.sum() < 50:
                break
            p, q, n = P[ok], tgt[j[ok]], tgt_n[j[ok]]
            rid = reg_id[ok]
            r = np.einsum("ij,ij->i", n, p - q) - s[rid]
            w = _tukey(r, max(k, max_corr / 2))
            # J: d r / d [w_y, tx, ty, tz, s]; rotation about y: d(Ry p)/dθ = (p_z, 0, -p_x)
            dp = np.stack([p[:, 2], np.zeros(len(p)), -p[:, 0]], -1)
            onehot = -(rid[:, None] == np.arange(n_reg)[None, :]).astype(float)
            J = np.column_stack([np.einsum("ij,ij->i", n, dp), n, onehot])[:, :n_par]
            A = J.T @ (J * w[:, None])
            g = J.T @ (w * r)
            if prior_T is not None and prior_w > 0:  # weak pull towards the landmark prior
                dT = xform.inv(prior_T) @ T
                th = np.arctan2(dT[0, 2], dT[0, 0])
                reg = np.zeros(n_par)
                reg[0], reg[1:4] = th, dT[:3, 3]
                A[:4, :4] += prior_w * np.diag([1e4, 1, 1, 1])
                g[:4] += prior_w * np.array([1e4, 1, 1, 1]) * reg[:4]
            A += np.eye(n_par) * 1e-6
            x = -np.linalg.solve(A, g)
            step = xform.make(yaw(np.degrees(x[0])), x[1:4])
            T = step @ T
            if solve_offset:
                s += x[4:4 + n_reg]
            if np.abs(x[:4]).max() < 1e-4:
                break
    if fit_mask is not None:
        src, reg_id = src[fit_mask], reg_id[fit_mask]
    P = xform.apply(T, src)
    d, j = tree.query(P, distance_upper_bound=5.0 + float(np.abs(s).max()))
    ok = np.isfinite(d)
    if ok.sum() == 0:
        return T, float(s[-1]), float("inf"), 0.0
    r = np.einsum("ij,ij->i", tgt_n[j[ok]], P[ok] - tgt[j[ok]]) - s[reg_id[ok]]
    inl = np.abs(r) < 2.5
    rmse = float(np.sqrt(np.mean(r[inl] ** 2))) if inl.any() else float("inf")
    return T, float(s[-1]), rmse, float(inl.sum() / len(src))


def _sample(mesh, z_lo: float, z_hi: float, n: int, seed: int = 0):
    V = np.asarray(mesh.vertices)
    N = np.asarray(mesh.vertex_normals)
    sel = np.flatnonzero((V[:, 2] > z_lo) & (V[:, 2] < z_hi))
    if len(sel) > n:
        sel = np.random.default_rng(seed).choice(sel, n, replace=False)
    return V[sel], N[sel]


def register(ref_skin, new_skin, ref_lm: dict, new_lm: dict, crop=(-30.0, 160.0),
             rmse_gate: float = 2.5, fitness_gate: float = 0.6, T_init: np.ndarray | None = None) -> Registration:
    """``*_skin`` are trimeshes in their own ArmFrame (mm); landmarks likewise."""
    names = [k for k in ("wrist", "thumb_cmc", "thumb_tip", "index_mcp", "middle_mcp", "pinky_mcp",
                         "radial_styloid", "ulnar_styloid") if k in ref_lm and k in new_lm]
    if T_init is None:
        T_init = kabsch_yaw(np.array([new_lm[k] for k in names]), np.array([ref_lm[k] for k in names])) \
            if len(names) >= 3 else np.eye(4)
    tgt, tgt_n = _sample(ref_skin, crop[0] - 20, crop[1] + 20, 40000)
    src, _ = _sample(new_skin, crop[0], crop[1], 8000, seed=1)
    # hand (and wrist crease) vs forearm get their own offsets (the swelling is not uniform). The fit
    # is judged on the hand and wrist (z < 50), whose shape is the same in both scans; a sleeve or a
    # bandage over the forearm is wrinkled far past the 2.5 mm inlier band (a real sweater rescan:
    # hand/wrist 0.8 inliers, sleeve 0.05-0.3) and must not veto a good alignment.
    anchor = src[:, 2] < 50.0
    if anchor.sum() < 200:
        anchor = None
    T, s, rmse, fit = icp_offset(src, tgt, tgt_n, T_init, regions=(src[:, 2] >= 15.0).astype(int),
                                 fit_mask=anchor)
    if not (rmse < rmse_gate and fit > fitness_gate):
        return Registration(T_init, rmse, fit, s, used_icp=False, warning=True)
    return Registration(T, rmse, fit, s, used_icp=True, warning=False)
