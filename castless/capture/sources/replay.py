"""Replay a recorded scan folder through the same interface as the live source."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Iterator

import numpy as np

from castless.capture.sources.base import FrameSource
from castless.core.scanio import Frame, ScanReader


class ReplaySource(FrameSource):
    name = "replay"

    def __init__(self, folder: Path, speed: float = 0.0, load_rgb: bool = True, stride: int = 1):
        """``speed`` 1.0 = real time, 0 = as fast as possible. ``stride`` > 1 skips frames (a fast replay
        of a long recording: neighbouring frames see nearly the same thing)."""
        self.stride = max(1, int(stride))
        self.max_lag_s = 0.25  # a timed replay this far behind schedule skips frames to catch up
        self.skipped = 0
        self.reader = ScanReader(folder)
        m = self.reader.meta
        self.rgb_wh, self.depth_wh = tuple(m.rgb_wh), tuple(m.depth_wh)
        self.K_rgb = np.array(m.K_rgb, float)
        self.fps = m.fps
        self.device = f"replay:{m.device}"
        self.speed = speed
        self.load_rgb = load_rgb
        self._stopped = False

    def start(self) -> None:
        self._stopped = False

    def stop(self) -> None:
        self._stopped = True

    def frames(self) -> Iterator[Frame]:
        t0 = time.perf_counter()
        first = float(self.reader.t[0]) if len(self.reader) else 0.0
        n = len(self.reader)
        self.skipped = 0
        for i in range(0, n, self.stride):
            if self._stopped:
                return
            if self.speed > 0:
                due = (float(self.reader.t[i]) - first) / self.speed
                wait = due - (time.perf_counter() - t0)
                if wait > 0:
                    time.sleep(wait)
                elif -wait > self.max_lag_s and i + self.stride < n:
                    # Fusion is falling behind (a heavy recording): skip this frame to stay on schedule.
                    # Neighbouring frames see almost the same thing; the last frame is always kept.
                    self.skipped += 1
                    continue
            yield self.reader.frame(i, load_rgb=self.load_rgb)

    def poses(self):
        hi = self.reader.poses_hi()
        if hi is None:
            return iter(())
        t, T = hi
        return iter(zip(t.tolist(), T))
