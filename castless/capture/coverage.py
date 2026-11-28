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
