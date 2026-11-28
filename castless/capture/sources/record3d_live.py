"""Live iPhone capture over USB through the ``record3d`` package.

Hardware path: NOT exercised by the automated tests (no phone in CI). Needs the Record3D app with
USB streaming unlocked and Apple Mobile Device support (iTunes / Apple Devices) on Windows.

record3d gives, per frame: depth (float32 metres), RGB (uint8), confidence (0..2), the RGB
intrinsics (fx, fy, tx, ty) and the ARKit camera pose (quaternion + translation, camera-to-world).
"""
from __future__ import annotations

import queue
import threading
import time
from typing import Iterator

import numpy as np

from castless.capture.sources.base import FrameSource, SourceError
from castless.core.scanio import Frame


def quat_to_T(qx, qy, qz, qw, tx, ty, tz) -> np.ndarray:
    from scipy.spatial.transform import Rotation

    T = np.eye(4)
    T[:3, :3] = Rotation.from_quat([qx, qy, qz, qw]).as_matrix()
    T[:3, 3] = [tx, ty, tz]
    return T


class Record3DSource(FrameSource):
    name = "record3d"

    def __init__(self, device_index: int = 0, timeout_s: float = 5.0):
        self.device_index = device_index
        self.timeout_s = timeout_s
        self._q: queue.Queue = queue.Queue(maxsize=4)
        self._poses: queue.Queue = queue.Queue(maxsize=600)
        self._stream = None
        self._stop = threading.Event()
        self._i = 0
        self.rgb_wh = (0, 0)
        self.depth_wh = (256, 192)
        self.K_rgb = np.eye(3)

    def start(self) -> None:
        try:
            from record3d import Record3DStream
        except ImportError as e:  # pragma: no cover - depends on the machine
            raise SourceError("E_NO_DEVICE", f"record3d is not installed: {e}",
                              "Use replay, or import a .r3d recording") from e
        devs = Record3DStream.get_connected_devices()
        if len(devs) <= self.device_index:
            raise SourceError("E_NO_DEVICE", "No iPhone found over USB",
                              "Plug in the phone, open Record3D, enable USB streaming")
        dev = devs[self.device_index]
        self.device = f"record3d:{getattr(dev, 'udid', '')}"
        s = Record3DStream()
        s.on_new_frame = self._on_frame
        s.on_stream_stopped = lambda: self._stop.set()
        s.connect(dev)
        self._stream = s
        self._t0 = time.perf_counter()

    def _on_frame(self) -> None:
        s = self._stream
        if s is None:
            return
        depth_m = np.asarray(s.get_depth_frame(), dtype=np.float32)
        rgb = np.asarray(s.get_rgb_frame())
        conf = np.asarray(s.get_confidence_frame())
        k = s.get_intrinsic_mat()
        p = s.get_camera_pose()
        T = quat_to_T(p.qx, p.qy, p.qz, p.qw, p.tx, p.ty, p.tz)
        t = time.perf_counter() - self._t0
        self.rgb_wh = (rgb.shape[1], rgb.shape[0])
        self.depth_wh = (depth_m.shape[1], depth_m.shape[0])
        self.K_rgb = np.array([[k.fx, 0, k.tx], [0, k.fy, k.ty], [0, 0, 1.0]])
        depth_mm = np.nan_to_num(depth_m * 1000.0, nan=0.0).clip(0, 65535).astype(np.uint16)
        if conf.size == 0:
            conf = np.full(depth_mm.shape, 2, np.uint8)
        try:
            self._poses.put_nowait((t, T))
        except queue.Full:
            pass
        frame = Frame(self._i, t, T, rgb.copy(), depth_mm, conf.astype(np.uint8))
        self._i += 1
        try:
            self._q.put_nowait(frame)
        except queue.Full:  # consumer is slow: drop the oldest
            try:
                self._q.get_nowait()
            except queue.Empty:
                pass
            self._q.put_nowait(frame)

    def frames(self) -> Iterator[Frame]:
        while not self._stop.is_set():
            try:
                yield self._q.get(timeout=self.timeout_s)
            except queue.Empty:
                raise SourceError("E_NO_DEVICE", "Record3D stream stalled", "Check the cable and the app")

    def poses(self):
        while not self._stop.is_set():
            try:
                yield self._poses.get(timeout=0.5)
            except queue.Empty:
                continue

    def stop(self) -> None:
        self._stop.set()
        if self._stream is not None:
            try:
                self._stream.disconnect()
            except Exception:
                pass
            self._stream = None
