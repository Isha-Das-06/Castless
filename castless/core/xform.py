"""Small rigid-transform helpers. Matrices are 4x4, points are (N,3)."""
from __future__ import annotations

import numpy as np


def apply(T: np.ndarray, P: np.ndarray) -> np.ndarray:
    P = np.asarray(P, float)
    return P @ T[:3, :3].T + T[:3, 3]


def apply_dir(T: np.ndarray, D: np.ndarray) -> np.ndarray:
    return np.asarray(D, float) @ T[:3, :3].T


def inv(T: np.ndarray) -> np.ndarray:
    R, t = T[:3, :3], T[:3, 3]
    out = np.eye(4)
    out[:3, :3] = R.T
    out[:3, 3] = -R.T @ t
    return out


def make(R: np.ndarray | None = None, t=None) -> np.ndarray:
    T = np.eye(4)
    if R is not None:
        T[:3, :3] = R
    if t is not None:
        T[:3, 3] = t
    return T


def unit(v) -> np.ndarray:
    v = np.asarray(v, float)
    n = np.linalg.norm(v)
    if n < 1e-12:
        raise ValueError("zero-length vector")
    return v / n


def rot_axis_angle(axis, deg: float) -> np.ndarray:
    from scipy.spatial.transform import Rotation

    return Rotation.from_rotvec(unit(axis) * np.radians(deg)).as_matrix()


def angle_deg(R: np.ndarray) -> float:
    c = (np.trace(R[:3, :3]) - 1) / 2
    return float(np.degrees(np.arccos(np.clip(c, -1, 1))))


def kabsch(A: np.ndarray, B: np.ndarray) -> np.ndarray:
    """Rigid T minimising |T(A) - B| (rows correspond)."""
    A, B = np.asarray(A, float), np.asarray(B, float)
    ca, cb = A.mean(0), B.mean(0)
    H = (A - ca).T @ (B - cb)
    U, _, Vt = np.linalg.svd(H)
    D = np.diag([1, 1, np.sign(np.linalg.det(Vt.T @ U.T))])
    R = Vt.T @ D @ U.T
    return make(R, cb - R @ ca)
