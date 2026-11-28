"""L1 cache: signed distance to the skin on a voxel grid in ArmFrame (plan section 9).

d > 0 outside the skin (air), d < 0 inside. Only the band -1 < d < 13 mm is "active". For each
active voxel we keep (z, theta, s, r): theta = 0 dorsal, positive towards +x; s = theta * R(z) is
arc length on the mean-radius cylinder, so (z, s) is the unwrapped arm space used by the 2D design
layer and by the flat pattern.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import trimesh

from castless import config
from castless.geometry.landmarks import Profile


@dataclass
class Grid:
    res: float
    origin: np.ndarray  # (3,) mm, centre of voxel (0,0,0)
    dims: tuple[int, int, int]
    d: np.ndarray  # (nx,ny,nz) float32 signed distance mm; +big where not computed
    active: np.ndarray  # (nx,ny,nz) bool
    idx: np.ndarray  # (M,) flat indices of active voxels
    P: np.ndarray  # (M,3) float32 positions
    z: np.ndarray
    theta: np.ndarray
    s: np.ndarray
    r: np.ndarray
    dA: np.ndarray  # d at active voxels

    @property
    def shape(self) -> tuple[int, int, int]:
        return self.dims

    def world_of_index(self, ijk: np.ndarray) -> np.ndarray:
        return self.origin + np.asarray(ijk, float) * self.res

    def sample_d(self, P: np.ndarray) -> np.ndarray:
        """Trilinear lookup of the signed distance at arbitrary points (mm)."""
        from scipy.ndimage import map_coordinates

        q = (np.asarray(P, float) - self.origin) / self.res
        return map_coordinates(self.d, q.T, order=1, mode="nearest")

    def save(self, path) -> None:
        np.savez_compressed(path, res=self.res, origin=self.origin, dims=np.array(self.dims), d=self.d)


def signed_distance(skin: trimesh.Trimesh, P: np.ndarray) -> np.ndarray:
    """Closest point + face normal sign. Works on open meshes (plan section 3)."""
    import open3d as o3d

    sc = o3d.t.geometry.RaycastingScene()
    sc.add_triangles(o3d.core.Tensor(np.asarray(skin.vertices, np.float32)),
                     o3d.core.Tensor(np.asarray(skin.faces, np.uint32)))
    out = np.empty(len(P), np.float32)
    step = 1_500_000
    for i in range(0, len(P), step):
        Q = o3d.core.Tensor(np.asarray(P[i:i + step], np.float32))
        ans = sc.compute_closest_points(Q)
        cp = ans["points"].numpy()
        n = ans["primitive_normals"].numpy()
        diff = P[i:i + step] - cp
        dist = np.linalg.norm(diff, axis=1)
        sgn = np.sign(np.einsum("ij,ij->i", diff, n))
        sgn[sgn == 0] = 1
        out[i:i + step] = dist * sgn
    return out


def grid_bounds(skin_arm: trimesh.Trimesh, z_min: float, z_max: float, pad: float = 14.0):
    V = np.asarray(skin_arm.vertices)
    sel = (V[:, 2] > z_min - pad) & (V[:, 2] < z_max + pad)
    lo = V[sel].min(0) - pad
    hi = V[sel].max(0) + pad
    lo[2], hi[2] = max(lo[2], z_min - pad), min(hi[2], z_max + pad)
    return lo, hi


def build_grid(skin_arm: trimesh.Trimesh, prof: Profile, res: float, z_min: float, z_max: float,
               coarse: "Grid | None" = None) -> Grid:
    lo, hi = grid_bounds(skin_arm, z_min, z_max)
    dims = tuple(int(np.ceil((hi[k] - lo[k]) / res)) + 1 for k in range(3))
    origin = lo
    gi = [origin[k] + np.arange(dims[k]) * res for k in range(3)]
    big = np.float32(1e3)
    if coarse is not None:
        # only voxels whose nearest coarse voxel is near the band are computed exactly
        near_c = (coarse.d > config.BAND_MIN_MM - coarse.res) & (coarse.d < config.BAND_MAX_MM + coarse.res)
        ci = [np.clip(np.rint((gi[k] - coarse.origin[k]) / coarse.res).astype(int), 0, coarse.dims[k] - 1)
              for k in range(3)]
        need = near_c[np.ix_(*ci)]
        nidx = np.flatnonzero(need)
        ii, jj, kk = np.unravel_index(nidx, dims)
        Pn = np.stack([gi[0][ii], gi[1][jj], gi[2][kk]], -1).astype(np.float32)
        d = np.full(int(np.prod(dims)), big, np.float32)
        d[nidx] = signed_distance(skin_arm, Pn)
    else:
        X, Y, Z = np.meshgrid(*gi, indexing="ij")
        P = np.stack([X.ravel(), Y.ravel(), Z.ravel()], -1).astype(np.float32)
        d = signed_distance(skin_arm, P)
    d = d.reshape(dims)
    active = (d > config.BAND_MIN_MM) & (d < config.BAND_MAX_MM)
    idx = np.flatnonzero(active)
    ii, jj, kk = np.unravel_index(idx, dims)
    PA = np.stack([gi[0][ii], gi[1][jj], gi[2][kk]], -1).astype(np.float32)
    z = PA[:, 2]
    cx = np.interp(z, prof.z, prof.cx)
    cy = np.interp(z, prof.z, prof.cy)
    Rz = np.interp(z, prof.z, prof.R)
    dx, dy = PA[:, 0] - cx, PA[:, 1] - cy
    theta = np.arctan2(dx, dy)
    return Grid(res, origin, dims, d, active, idx, PA, z, theta.astype(np.float32),
                (theta * Rz).astype(np.float32), np.hypot(dx, dy).astype(np.float32), d.ravel()[idx])
