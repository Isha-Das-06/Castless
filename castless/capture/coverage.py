"""Observation-count grid (4 mm) used for point-frame obs counts and scan coverage."""
from __future__ import annotations

import numpy as np

from castless import config

_OFF = 1 << 20  # keys are packed as three 21-bit unsigned ints


def _keys(P_mm: np.ndarray, voxel: float) -> np.ndarray:
    q = np.floor(np.asarray(P_mm) / voxel).astype(np.int64) + _OFF
    return (q[:, 0] << 42) | (q[:, 1] << 21) | q[:, 2]


def _unkey(k: np.ndarray, voxel: float) -> np.ndarray:
    m = (1 << 21) - 1
    q = np.stack([(k >> 42) & m, (k >> 21) & m, k & m], -1) - _OFF
    return (q + 0.5) * voxel


class CountGrid:
    """How many frames saw each voxel (counted once per frame)."""

    def __init__(self, voxel_mm: float = config.COVERAGE_VOXEL_MM):
        self.voxel = voxel_mm
        self.keys = np.zeros(0, np.int64)  # sorted
        self.counts = np.zeros(0, np.int32)

    def add(self, P_mm: np.ndarray) -> None:
        if len(P_mm) == 0:
            return
        k = np.unique(_keys(P_mm, self.voxel))
        allk = np.concatenate([self.keys, k])
        allc = np.concatenate([self.counts, np.ones(len(k), np.int32)])
        uk, inv = np.unique(allk, return_inverse=True)
        c = np.zeros(len(uk), np.int32)
        np.add.at(c, inv, allc)
        self.keys, self.counts = uk, c

    def lookup(self, P_mm: np.ndarray) -> np.ndarray:
        if len(self.keys) == 0 or len(P_mm) == 0:
            return np.zeros(len(P_mm), np.int32)
        k = _keys(P_mm, self.voxel)
        i = np.clip(np.searchsorted(self.keys, k), 0, len(self.keys) - 1)
        return np.where(self.keys[i] == k, self.counts[i], 0)

    def centers(self) -> tuple[np.ndarray, np.ndarray]:
        return _unkey(self.keys, self.voxel), self.counts

    def __len__(self) -> int:
        return len(self.keys)


REGION_PROMPTS = {
    "thumb": "Sweep over the thumb side of the hand",
    "wrist": "Hold over the wrist and tilt both ways",
    "forearm": "Move slowly along the forearm towards the elbow",
}


def coverage_report(grid: CountGrid, table_n=(0.0, 1.0, 0.0), table_d_mm: float = 0.0, min_count: int = 2,
                    arc_deg: float = 200.0, dt: float = 10.0, dth_deg: float = 15.0) -> dict:
    """Unwrap the seen voxels around the arm axis and count covered (t, theta) cells.

    Expected cells span the dorsal ``arc_deg`` over the seen length. Regions are thirds of the
    length; the distal third (thumb/hand) is the end whose top is lower (the hand is thinner).
    """
    P, c = grid.centers()
    empty = {"pct": 0.0, "regions": {"thumb": 0.0, "wrist": 0.0, "forearm": 0.0}, "prompt": None,
             "focus_region": None}
    if len(P) < 200:
        return empty
    n = np.asarray(table_n, float)
    n /= np.linalg.norm(n)
    h = P @ n + table_d_mm
    keep = h > 3.0
    P, c, h = P[keep], c[keep], h[keep]
    if len(P) < 200:
        return empty
    Q = P - np.outer(P @ n, n)
    mu = Q.mean(0)
    _, _, Vt = np.linalg.svd(Q - mu, full_matrices=False)
    ax = Vt[0] - (Vt[0] @ n) * n
    ax /= np.linalg.norm(ax)
    t = (Q - mu) @ ax
    lat_dir = np.cross(n, ax)
    lat = (Q - mu) @ lat_dir
    t0, t1 = np.percentile(t, [2, 98])
    # per-slice axis height: half the top height
    tb = np.clip(((t - t0) / dt).astype(int), 0, max(int((t1 - t0) / dt), 1))
    nb = tb.max() + 1
    top = np.zeros(nb)
    for b in range(nb):
        sel = tb == b
        top[b] = np.percentile(h[sel], 95) if sel.sum() > 5 else np.nan
    top = np.where(np.isfinite(top), top, np.nanmedian(top))
    lat_c = np.array([np.median(lat[tb == b]) if (tb == b).any() else 0.0 for b in range(nb)])
    th = np.degrees(np.arctan2(lat - lat_c[tb], h - top[tb] / 2))
    half = arc_deg / 2
    thb = np.floor((th + half) / dth_deg).astype(int)
    n_th = int(np.ceil(arc_deg / dth_deg))
    ok = (thb >= 0) & (thb < n_th) & (c >= min_count)
    cov = np.zeros((nb, n_th), bool)
    cov[tb[ok], thb[ok]] = True
    thirds = np.array_split(np.arange(nb), 3)
    hand_first = np.nanmean(top[thirds[0]]) < np.nanmean(top[thirds[-1]])
    order = ["thumb", "wrist", "forearm"] if hand_first else ["forearm", "wrist", "thumb"]
    regions = {name: float(cov[idx].mean() * 100) if len(idx) else 0.0 for name, idx in zip(order, thirds)}
    pct = float(cov.mean() * 100)
    focus = min(regions, key=regions.get)
    prompt = REGION_PROMPTS[focus] if pct < 85 or regions[focus] < 70 else None
    return {"pct": round(pct, 1), "regions": {k: round(v, 1) for k, v in regions.items()},
            "prompt": prompt, "focus_region": focus if prompt else None}
