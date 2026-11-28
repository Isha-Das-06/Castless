"""TSDF fusion with table removal (plan sections 1.1, 6, 9).

* Poses arrive as ARKit camera-to-world (metres). Open3D wants OpenCV world-to-camera:
  ``T_cv = T_arkit @ diag(1,-1,-1,1)``, extrinsic = inv(T_cv).
* Only confidence-2 pixels are kept, depth is capped at ``depth_max``.
* The table is found once by RANSAC (normal close to ARKit +y, which is gravity-up) and every
  pixel within ``table_clear_mm`` of it, or below it, is dropped before integration, so the
  fused skin is open on the volar side.
* Frames whose camera moves faster than 3 cm per 1/60 s are rejected as tracking jumps.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from castless import config
from castless.capture.coverage import CountGrid
from castless.core.scanio import Frame, arkit_to_cv


@dataclass
class TablePlane:
    n: np.ndarray  # unit normal, world, pointing up (towards the arm)
    d: float  # n . p + d = 0, metres
    inlier_frac: float = 0.0

    def height_m(self, P: np.ndarray) -> np.ndarray:
        return P @ self.n + self.d

    def to_json(self) -> dict:
        return {"n": self.n.tolist(), "d_m": float(self.d), "frame": "world_m", "inlier_frac": self.inlier_frac}

    @staticmethod
    def from_json(d: dict) -> "TablePlane":
        return TablePlane(np.array(d["n"], float), float(d["d_m"]), float(d.get("inlier_frac", 0)))


def backproject(depth_mm: np.ndarray, K: np.ndarray, T_wc_arkit: np.ndarray, mask: np.ndarray | None = None,
                stride: int = 1) -> np.ndarray:
    """World points (metres) of the valid depth pixels."""
    d = depth_mm[::stride, ::stride].astype(np.float64) / 1000.0
    h, w = d.shape
    v, u = np.mgrid[0:h, 0:w]
    u = u * stride  # OpenCV convention: pixel centres at integer coordinates
    v = v * stride
    ok = d > 0
    if mask is not None:
        ok &= mask[::stride, ::stride]
    z = d[ok]
    P = np.stack([(u[ok] - K[0, 2]) / K[0, 0] * z, (v[ok] - K[1, 2]) / K[1, 1] * z, z], -1)
    T = arkit_to_cv(T_wc_arkit)
    return P @ T[:3, :3].T + T[:3, 3]


def fit_table(points_m: np.ndarray, dist_m: float = 0.003, up=(0.0, 1.0, 0.0), min_dot: float = 0.985,
              tries: int = 4, max_below: float = 0.05, below_band_m: float = 0.12) -> TablePlane | None:
    """RANSAC a near-horizontal plane (ARKit +y is gravity-up) with almost nothing just below it.

    The "below" test rejects planes fitted to the top of the arm, which have the rest of the arm a
    few cm below. It only looks ``below_band_m`` down: the floor seen past the table edge must not
    veto the real table (a real rescan then took the floor, 30 cm down, and its "arm" was the laptop).
    Of the planes that pass, the highest wins: the floor can be the bigger plane in view."""
    import open3d as o3d

    up = np.asarray(up, float)
    pts = points_m
    found: list[TablePlane] = []
    try:  # RANSAC is random: seed it so the same scan always finds the same table
        o3d.utility.random.seed(0)
    except AttributeError:  # pragma: no cover  (older Open3D)
        pass
    for _ in range(tries):
        if len(pts) < 500:
            return None
        pc = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(pts))
        (a, b, c, d), inl = pc.segment_plane(dist_m, 3, 400)
        n = np.array([a, b, c])
        s = np.linalg.norm(n)
        n, d = n / s, d / s
        if n @ up < 0:
            n, d = -n, -d
        h = points_m @ n + d
        below = float(((h < -3 * dist_m) & (h > -below_band_m)).mean())
        if n @ up >= min_dot and below <= max_below and len(inl) >= 0.03 * len(points_m):
            found.append(TablePlane(n, float(d), len(inl) / len(points_m)))
        pts = np.delete(pts, inl, axis=0)
    return min(found, key=lambda t: t.d) if found else None  # height along +y is -d: highest = smallest d


@dataclass
class FusionStats:
    seen: int = 0
    integrated: int = 0
    rejected_jump: int = 0
    rejected_empty: int = 0
    warnings: list[str] = field(default_factory=list)


class Fusion:
    def __init__(self, K_depth: np.ndarray, depth_wh=(256, 192), voxel_mm: float = config.TSDF_VOXEL_MM,
                 trunc_mm: float = config.TSDF_TRUNC_MM, depth_max_m: float = config.DEPTH_MAX_M,
                 table: TablePlane | None = None, table_clear_mm: float = 3.0,
                 integrate_every: int = config.INTEGRATE_EVERY, block_count: int = 60000):
        import open3d as o3d
        import open3d.core as o3c

        self.o3d, self.o3c = o3d, o3c
        self.K = np.asarray(K_depth, float)
        self.depth_wh = tuple(depth_wh)
        self.voxel_m = voxel_mm / 1000.0
        self.trunc_mult = trunc_mm / voxel_mm
        self.depth_max = depth_max_m
        self.table = table
        self.table_clear_m = table_clear_mm / 1000.0
        self.integrate_every = max(1, integrate_every)
        self.stats = FusionStats()
        self._pending: list[Frame] = []
        self._recent: list[Frame] = []  # last frames, for finding the table late
        self._last_T: np.ndarray | None = None
        self._last_t: float | None = None
        self._intr = o3c.Tensor(self.K, o3c.Dtype.Float64)
        self.counts = CountGrid(config.COVERAGE_VOXEL_MM)
        self.no_table = False
        self.display_origin_mm: np.ndarray | None = None
        self.vbg = o3d.t.geometry.VoxelBlockGrid(
            attr_names=("tsdf", "weight"), attr_dtypes=(o3c.float32, o3c.float32), attr_channels=((1), (1)),
            voxel_size=self.voxel_m, block_resolution=8, block_count=block_count, device=o3c.Device("CPU:0"))

    # -------------------------------------------------------------- frames

    def _is_jump(self, f: Frame) -> bool:
        if self._last_T is None:
            return False
        dt = max(f.t - (self._last_t or f.t), 1 / 60.0)
        step = np.linalg.norm(f.T_wc[:3, 3] - self._last_T[:3, 3])
        return step > config.POSE_JUMP_MAX_M * dt * 60.0

    def clean_depth(self, f: Frame) -> np.ndarray:
        depth = f.depth_mm.copy()
        if f.conf is not None:
            depth[f.conf < config.CONF_KEEP] = 0
        depth[depth > self.depth_max * 1000] = 0
        if self.table is not None:
            # drop table pixels and anything below it
            h, w = depth.shape
            P = backproject(depth, self.K, f.T_wc)
            hgt = self.table.height_m(P)
            vv, uu = np.nonzero(depth > 0)
            drop = hgt < self.table_clear_m
            depth[vv[drop], uu[drop]] = 0
        return depth

    def add_frame(self, f: Frame) -> bool:
        """Returns True if the frame was integrated."""
        self.stats.seen += 1
        if f.depth_mm is None:
            return False
        if not np.isfinite(f.T_wc).all():  # tracking lost
            self.stats.rejected_jump += 1
            return False
        if self._is_jump(f):
            self.stats.rejected_jump += 1
            self._last_T, self._last_t = f.T_wc, f.t
            return False
        self._last_T, self._last_t = f.T_wc, f.t
        if (self.stats.seen - 1) % self.integrate_every:
            return False
        if self.table is None and not self.no_table:
            self._pending.append(f)
            if len(self._pending) >= 3:
                self._estimate_table()
            return False
        if self.no_table:
            # A recording that starts with the low side passes barely sees the table; keep looking
            # (a real Stray scan: no table in the first two thirds, an obvious one when looking down).
            self._recent.append(f)
            self._recent = self._recent[-3:]
            if len(self._recent) == 3 and self.stats.integrated % 10 == 0:
                P = np.vstack([backproject(g.depth_mm, self.K, g.T_wc, None if g.conf is None else g.conf >= 2,
                                           stride=2) for g in self._recent])
                P = P[np.linalg.norm(P - P.mean(0), axis=1) < 1.0]
                t = fit_table(P)
                if t is not None:
                    self.table, self.no_table = t, False
                    self.stats.warnings.append("table found late in the recording")
        return self._integrate(f)

    def _estimate_table(self) -> None:
        P = np.vstack([backproject(f.depth_mm, self.K, f.T_wc, None if f.conf is None else f.conf >= 2, stride=2)
                       for f in self._pending])
        P = P[np.linalg.norm(P - P.mean(0), axis=1) < 1.0]
        self.table = fit_table(P)
        if self.table is None:
            if len(self._pending) < 12:
                return
            self.stats.warnings.append("no table plane found; fusing everything")
            self.no_table = True
            pend, self._pending = self._pending, []
            for f in pend:
                self._integrate(f, use_table=False)
            return
        pend, self._pending = self._pending, []
        for f in pend:
            self._integrate(f)

    def flush(self) -> None:
        if self._pending:
            self._estimate_table()
            if self._pending:  # still no table with few frames
                pend, self._pending = self._pending, []
                for f in pend:
                    self._integrate(f, use_table=False)

    def _integrate(self, f: Frame, use_table: bool = True) -> bool:
        o3d, o3c = self.o3d, self.o3c
        saved = self.table
        if not use_table:
            self.table = None
        depth = self.clean_depth(f)
        self.table = saved
        # A real phone sweep has frames looking past the arm (everything beyond depth_max) or away
        # from it: nothing to integrate. Open3D aborts on such a frame, so skip it instead.
        if not ((depth > 0) & (depth <= self.depth_max * 1000.0)).any():
            self.stats.rejected_empty += 1
            return False
        img = o3d.t.geometry.Image(o3c.Tensor(np.ascontiguousarray(depth.astype(np.uint16))))
        extr = o3c.Tensor(np.linalg.inv(arkit_to_cv(f.T_wc)), o3c.Dtype.Float64)
        try:
            coords = self.vbg.compute_unique_block_coordinates(img, self._intr, extr, 1000.0, self.depth_max,
                                                               self.trunc_mult)
            self.vbg.integrate(coords, img, self._intr, extr, 1000.0, self.depth_max, self.trunc_mult)
        except RuntimeError:  # "No block is touched": the in-range pixels fell outside the volume
            self.stats.rejected_empty += 1
            return False
        self.counts.add(backproject(depth, self.K, f.T_wc, stride=2) * 1000.0)
        self.stats.integrated += 1
        return True

    # -------------------------------------------------------------- output

    def extract_points_mm(self, weight_threshold: float = 1.0) -> np.ndarray:
        """Voxel surface points with accumulated weight above ``weight_threshold`` (strict)."""
        try:
            pc = self.vbg.extract_point_cloud(weight_threshold)
        except RuntimeError:  # Open3D raises on an empty grid
            return np.zeros((0, 3))
        if pc.is_empty():
            return np.zeros((0, 3))
        return pc.point.positions.numpy().astype(np.float64) * 1000.0

    def extract_mesh_mm(self, weight_threshold: float = 1.0):
        """World-mm trimesh of the fused surface (may be empty)."""
        import trimesh

        try:
            m = self.vbg.extract_triangle_mesh(weight_threshold)
        except RuntimeError:
            return trimesh.Trimesh()
        if m.is_empty():
            return trimesh.Trimesh()
        V = m.vertex.positions.numpy().astype(np.float64) * 1000.0
        F = m.triangle.indices.numpy().astype(np.int64)
        return trimesh.Trimesh(V, F, process=True)


    # -------------------------------------------------------------- streaming

    def display_transform(self) -> np.ndarray:
        """World mm -> provisional display frame (y up, origin on the table under the arm).

        Used for live point frames before landmarks define the ArmFrame."""
        T = np.eye(4)
        if self.display_origin_mm is None:
            P, _ = self.counts.centers()
            if len(P) == 0:
                return T
            c = np.median(P, axis=0)
            if self.table is not None:
                n = self.table.n
                c = c - (c / 1000.0 @ n + self.table.d) * 1000.0 * n
            self.display_origin_mm = c
        T[:3, 3] = -self.display_origin_mm
        return T

    def point_frame(self, scan_no: int, seq: int, voxel_mm: float = config.POINT_FRAME_VOXEL_MM,
                    max_points: int = 40000, flags: int = 0) -> bytes:
        from castless.core.wire import pack_point_frame

        P = self.extract_points_mm()
        if len(P):
            q = np.floor(P / voxel_mm).astype(np.int64)
            q -= q.min(axis=0)
            span = q.max(axis=0) + 1
            key = (q[:, 0] * span[1] + q[:, 1]) * span[2] + q[:, 2]  # 1-D key: far faster than unique(axis=0)
            _, first = np.unique(key, return_index=True)
            P = P[first]
            if len(P) > max_points:
                P = P[np.random.default_rng(seq).choice(len(P), max_points, replace=False)]
        obs = np.minimum(self.counts.lookup(P), 255).astype(np.uint8)
        T = self.display_transform()
        return pack_point_frame(scan_no, seq, P @ T[:3, :3].T + T[:3, 3], obs, flags)


def fuse_source(source, fusion: Fusion | None = None, on_frame=None) -> Fusion:
    """Run a whole source through fusion. ``on_frame(i, fusion)`` is called after each frame."""
    source.start()  # live sources only know their intrinsics after start / the first frame
    try:
        for i, f in enumerate(source.frames()):
            if fusion is None:
                fusion = Fusion(source.K_depth, source.depth_wh)
            fusion.add_frame(f)
            if on_frame:
                on_frame(i, fusion)
    finally:
        source.stop()
    if fusion is None:
        raise RuntimeError("E_LOW_COVERAGE: the source produced no frames")
    fusion.flush()
    return fusion
