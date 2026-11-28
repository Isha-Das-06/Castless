"""Frame source interface. Live capture and replay are interchangeable behind it."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Iterator

import numpy as np

from castless.core.scanio import Frame


class SourceError(RuntimeError):
    def __init__(self, code: str, message: str, hint: str | None = None):
        super().__init__(message)
        self.code = code
        self.hint = hint


class FrameSource(ABC):
    """Yields frames with ARKit camera-to-world poses (metres), uint16 mm depth and 0..2 confidence."""

    name: str = "source"
    rgb_wh: tuple[int, int]
    depth_wh: tuple[int, int]
    K_rgb: np.ndarray
    fps: float = 0.0
    device: str = ""

    @property
    def K_depth(self) -> np.ndarray:
        from castless.core.scanio import scale_K

        if not self.rgb_wh[0]:
            raise RuntimeError("intrinsics unknown until the first frame")
        return scale_K(self.K_rgb, self.depth_wh[0] / self.rgb_wh[0])

    @abstractmethod
    def start(self) -> None: ...

    @abstractmethod
    def frames(self) -> Iterator[Frame]: ...

    def poses(self) -> Iterator[tuple[float, np.ndarray]]:
        """Full-rate pose stream (for tap detection). Optional."""
        return iter(())

    def stop(self) -> None:
        pass

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.stop()
