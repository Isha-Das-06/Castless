"""Synthetic 60 Hz phone pose streams (ARKit camera-to-world, metres) for the tap detector.

``sweep_stream``: 20 s of scanning-like motion (smooth arcs, turnarounds, hand jitter).
``tap_stream``: hover, a fast approach along the skin normal, an abrupt stop with the phone's corner on
the target, then holding still. Returns the exact contact time.
"""
from __future__ import annotations

import numpy as np


def look_down(normal: np.ndarray) -> np.ndarray:
    """Camera rotation whose -z axis points along -normal (looking at the skin)."""
    f = -np.asarray(normal, float)
    f /= np.linalg.norm(f)
    up = np.array([1.0, 0, 0]) if abs(f[0]) < 0.9 else np.array([0, 0, 1.0])
    r = np.cross(f, up)
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    return np.stack([r, u, -f], 1)


def _T(R, p):
    T = np.eye(4)
    T[:3, :3], T[:3, 3] = R, p
    return T


def sweep_stream(seconds=20.0, rate=60.0, noise_m=0.0002, seed=0, centre=(0, 0.25, -0.4)):
    rng = np.random.default_rng(seed)
    t = np.arange(0, seconds, 1 / rate)
    c = np.asarray(centre)
    poses = []
    for tk in t:
        a = 0.9 * np.sin(2 * np.pi * tk / 6.0)  # sweep across the arm
        along = 0.12 * np.sin(2 * np.pi * tk / 9.0 + 0.7)
        pos = c + np.array([along, 0.05 * np.cos(a), 0.3 * np.sin(a)]) + rng.normal(0, noise_m, 3)
        R = look_down(np.array([0, np.cos(a), np.sin(a)]))
        poses.append(_T(R, pos))
    return t, np.array(poses)


def tap_stream(target_m, normal, offset_cam_m=(0.03, -0.07, 0.0), approach_m_s=0.4, hover_s=1.0, hold_s=0.6,
               rate=60.0, noise_m=0.0002, seed=1):
    """Returns (t, T_wc, t_contact)."""
    rng = np.random.default_rng(seed)
    n = np.asarray(normal, float) / np.linalg.norm(normal)
    R = look_down(n)
    o = np.asarray(offset_cam_m, float)
    start_gap = 0.10
    t_contact = hover_s + start_gap / approach_m_s
    t = np.arange(0, t_contact + hold_s, 1 / rate)
    poses = []
    for tk in t:
        if tk < hover_s:
            gap = start_gap + 0.005 * np.sin(2 * np.pi * tk)
        elif tk < t_contact:
            gap = start_gap - approach_m_s * (tk - hover_s)
        else:
            gap = 0.0
        tip = np.asarray(target_m) + n * max(gap, 0.0)
        pos = tip - R @ o + rng.normal(0, noise_m, 3)
        poses.append(_T(R, pos))
    return t, np.array(poses), t_contact
