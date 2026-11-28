"""Tap the phone on the arm to stamp a sticker there (plan section 9, "tap detection").

The phone pose streams at ~60 Hz. A tap is a fast approach followed by an abrupt stop:
  * speed in the window 0.30-0.035 s before now peaks above 0.20 m/s (Savitzky-Golay derivative),
  * over the last 0.035 s (3 samples) the phone is still: positions within 1.5 mm and raw speed below
    0.03 m/s, and the ratio peak / still speed exceeds 10,
  * the phone's tapping corner (``offset_cam``, metres in the ARKit camera frame) is within 3 cm of the
    skin, and the last tap was more than 1 s ago.
Speed comes from a Savitzky-Golay derivative of the positions. ``calibrate`` recovers ``offset_cam``
from three taps on one known point by linear least squares.

Hardware note: the stamp must happen in the same Record3D session as the scan (same world frame).
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np


@dataclass
class TapEvent:
    t: float
    tip_world_m: np.ndarray
    T_wc: np.ndarray
    snap_world_m: Optional[np.ndarray] = None
    normal: Optional[np.ndarray] = None
    snap_dist_m: float = 0.0


SkinQuery = Callable[[np.ndarray], tuple[np.ndarray, np.ndarray, float]]  # tip -> (point, normal, dist)


class TapDetector:
    def __init__(self, offset_cam_m=(0.0, 0.0, 0.0), skin_query: SkinQuery | None = None,
                 pre=0.30, post=0.035, v_fast=0.20, v_still=0.03, still_mm=1.5, ratio=10.0, max_snap_m=0.03,
                 refractory_s=1.0, buffer_s=0.8):
        self.offset = np.asarray(offset_cam_m, float)
        self.skin_query = skin_query
        self.pre, self.post = pre, post
        self.v_fast, self.v_still, self.ratio = v_fast, v_still, ratio
        self.still_m = still_mm / 1000.0
        self.max_snap = max_snap_m
        self.refractory = refractory_s
        self.buffer_s = buffer_s
        self.buf: deque[tuple[float, np.ndarray]] = deque()
        self.last_tap = -1e9
        self.armed = True

    def tip(self, T_wc: np.ndarray) -> np.ndarray:
        return (T_wc @ np.append(self.offset, 1.0))[:3]

    def speeds(self) -> tuple[np.ndarray, np.ndarray]:
        from scipy.signal import savgol_filter

        t = np.array([b[0] for b in self.buf])
        P = np.array([b[1][:3, 3] for b in self.buf])
        if len(t) >= 7:
            P = savgol_filter(P, 7, 2, axis=0)
        v = np.linalg.norm(np.gradient(P, t, axis=0), axis=1)
        return t, v

    def feed(self, t: float, T_wc: np.ndarray) -> Optional[TapEvent]:
        if not np.isfinite(T_wc).all():
            return None
        self.buf.append((float(t), np.asarray(T_wc, float)))
        while self.buf and self.buf[0][0] < t - self.buffer_s:
            self.buf.popleft()
        if not self.armed or len(self.buf) < 10 or t - self.last_tap < self.refractory:
            return None
        ts, v = self.speeds()
        pre = v[(ts > t - self.pre) & (ts < t - self.post)]
        post_m = ts >= t - self.post - 1e-6
        if len(pre) < 3 or post_m.sum() < 3:
            return None
        # stillness from raw positions: the smoothed derivative lags at the end of the buffer
        P = np.array([b[1][:3, 3] for b in self.buf])[post_m]
        spread = np.linalg.norm(P - P.mean(0), axis=1).max()
        v_post = float(np.mean(np.linalg.norm(np.diff(P, axis=0), axis=1) / np.diff(ts[post_m])))
        if not (pre.max() > self.v_fast and spread < self.still_m and v_post < self.v_still
                and pre.max() / max(v_post, 1e-3) > self.ratio):
            return None
        tip = self.tip(T_wc)
        ev = TapEvent(t, tip, T_wc)
        if self.skin_query is not None:
            p, n, d = self.skin_query(tip)
            if d > self.max_snap:
                return None
            ev.snap_world_m, ev.normal, ev.snap_dist_m = p, n, d
        self.last_tap = t
        return ev


def calibrate(T_list: list[np.ndarray], target_world_m: np.ndarray) -> tuple[np.ndarray, float]:
    """Offset o (camera frame) so that R_i o + t_i = target for every tap. Returns (o, rms m)."""
    A = np.vstack([T[:3, :3] for T in T_list])
    b = np.concatenate([np.asarray(target_world_m) - T[:3, 3] for T in T_list])
    o, *_ = np.linalg.lstsq(A, b, rcond=None)
    res = A @ o - b
    return o, float(np.sqrt(np.mean(res.reshape(-1, 3) ** 2) * 3))


def skin_query_from_mesh(V_world_m: np.ndarray, F: np.ndarray) -> SkinQuery:
    import open3d as o3d

    sc = o3d.t.geometry.RaycastingScene()
    sc.add_triangles(o3d.core.Tensor(np.asarray(V_world_m, np.float32)), o3d.core.Tensor(np.asarray(F, np.uint32)))

    def q(tip: np.ndarray):
        ans = sc.compute_closest_points(o3d.core.Tensor(np.asarray(tip, np.float32)[None]))
        p = ans["points"].numpy()[0].astype(float)
        n = ans["primitive_normals"].numpy()[0].astype(float)
        return p, n, float(np.linalg.norm(tip - p))

    return q
